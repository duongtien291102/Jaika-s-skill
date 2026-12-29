"""Worker-side mapping to existing v0.2 engines."""
import ast
import hashlib
import json
import os
from pathlib import Path
import sys

from .schema import BUSINESS, read_input


def same_expression(left, right):
    return ast.dump(ast.parse(left, mode="eval")) == ast.dump(ast.parse(right, mode="eval"))


def dispatch(request):
    cap = request["capability"]
    root = Path(request["root"])
    rel = request["fixture"]
    if cap in BUSINESS:
        from .business import run
        return run(request)
    if cap in ("ast", "contract", "smt"):
        data = read_input(root, rel)
        if hashlib.sha256(data).hexdigest() != request["fixture_sha256"]:
            return {"execution": "STALE", "reason": "FIXTURE_CHANGED"}
        source = data.decode("utf-8-sig")
    if cap in ("ast", "contract"):
        from ..contracts import verify_source_contracts_ast
        result = verify_source_contracts_ast(source, filename=rel)
        if not result.get("syntax_valid"):
            return {"execution": "ERROR", "verdict": "UNVERIFIED", "type": "STATIC_ANALYSIS"}
        return {"verdict": "UNVERIFIED", "type": "STATIC_ANALYSIS",
                "scope": {"counts": {"matched_violations": len(result["violations"])},
                          "limitations": ["AST observations only; no runtime or business verdict"]}}
    if cap == "smt":
        from ..smt_prover import prove_source_smt
        proofs = prove_source_smt(source, filename=rel, timeout_ms=1000)
        matching = [fn for fn in proofs["functions"] if fn["function"] == request["target"]]
        if len(matching) != 1:
            return {"execution": "UNSUPPORTED", "reason": "TARGET_UNRESOLVED"}
        fn = matching[0]
        expected_pre, expected_post = request["requires"], request["ensures"]
        actual_pre, actual_post = fn["preconditions"], fn["postconditions"]
        if not actual_post or not same_expression(actual_post, expected_post) or (
                (actual_pre or expected_pre) and not (actual_pre and expected_pre and same_expression(actual_pre, expected_pre))):
            return {"verdict": "UNVERIFIED", "type": "FORMAL_PROOF", "scope": {"detail": "Oracle scope mismatch"}}
        if fn["status"] == "PROVEN_ALL_X":
            return {"verdict": "VERIFIED", "type": "FORMAL_PROOF", "scope": fn}
        if fn["status"] == "COUNTEREXAMPLE" and fn["obligation"] == "postcondition":
            return {"verdict": "VIOLATED", "type": "FORMAL_COUNTEREXAMPLE", "scope": fn,
                    "witness": fn["counterexample"]}
        return {"execution": "UNSUPPORTED" if fn["status"] == "UNSUPPORTED" else "COMPLETE",
                "verdict": "UNVERIFIED", "type": "FORMAL_PROOF", "scope": fn}

    # Runtime adapters enter only with a vetted, exact-path approval in the parent.
    if hashlib.sha256(read_input(root, rel)).hexdigest() != request["fixture_sha256"]:
        return {"execution": "STALE", "reason": "FIXTURE_CHANGED"}
    os.environ["RATTEL_TRUSTED_PROJECT"] = str(root)
    if cap == "unittest":
        from ..project_runner import _run_plan
        test = Path(rel)
        if test.suffix != ".py" or not test.name.startswith("test_"):
            return {"execution": "UNSUPPORTED", "reason": "EXPECTS_UNITTEST_FILE"}
        item = _run_plan({"name": "python unittest", "runner": "unittest", "cwd": str(root),
                          "cmd": [sys.executable, "-B", "-m", "unittest", "discover", "-s",
                                  test.parent.as_posix(), "-p", test.name, "-v"]})
        parsed = item.get("test_result") or {}
        execution = {"pass": "COMPLETE", "fail": "ERROR", "timeout": "TIMEOUT"}.get(item["kind"], "BLOCKED")
        return {"execution": execution, "verdict": "UNVERIFIED", "type": "OBSERVED_TEST",
                "scope": {"counts": {k: parsed[k] for k in ("total", "passed", "failed") if k in parsed}}}
    if cap == "fuzz":
        from ..fuzzer import fuzz_project
        report = fuzz_project(root, files=[rel], max_cases=25, seed=request["seed"])
        return {"verdict": "UNVERIFIED", "type": "OBSERVED_TEST",
                "scope": {"counts": {key: report[key] for key in ("targets_tested", "total_cases_run")}}}
    return {"execution": "UNSUPPORTED"}


def main(raw):
    from .runner import OUTPUT_LIMIT
    from .. import governor
    budget = governor.Budget(output_bytes=OUTPUT_LIMIT, task_seconds=120, strict_children=True)
    try:
        request = json.loads(raw)
        token = governor.active.set(budget)
        try:
            result = dispatch(request)
        finally:
            governor.active.reset(token)
    except governor.BudgetExceeded as exc:
        status = "TIMEOUT" if "TIMEOUT" in str(exc) else "RESOURCE_LIMIT"
        result = {"execution": "CANCELLED" if str(exc) == "CANCELLED" else status, "reason": str(exc)}
    except governor.RequiredChildFailed:
        result = {"execution": "ERROR", "reason": "REQUIRED_CHILD_FAILED"}
    except MemoryError:
        result = {"memory_error": True}
    except Exception:
        result = {"execution": "ERROR", "reason": "ADAPTER_ERROR"}
    if budget.child_failure:
        result = {"execution": budget.child_failure, "reason":
                  "CHILD_MEMORY_ERROR" if budget.child_failure == "RESOURCE_LIMIT" else "REQUIRED_CHILD_FAILED"}
    try:
        output = json.dumps(result, ensure_ascii=True, allow_nan=False)
    except (TypeError, ValueError):
        output = '{"execution":"ERROR","reason":"SERIALIZATION_ERROR"}'
    if len(output) > OUTPUT_LIMIT:
        output = '{"execution":"RESOURCE_LIMIT","reason":"RESULT_LIMIT"}'
    sys.stdout.write(output)
