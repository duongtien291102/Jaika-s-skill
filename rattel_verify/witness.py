"""Replay the actual function body only by explicit caller opt-in, in a fresh interpreter."""
import ast
import copy
import json
import os
import subprocess
from . import governor
import sys
import time


def replay(source, node, finding, *, trusted=False, timeout_s=3):
    if not trusted or getattr(sys, "frozen", False):
        return {"status": "REPLAY_UNAVAILABLE", "reason": "Requires explicit trust and a Python interpreter"}
    from .smt_prover import _extract_predicates
    fn = copy.deepcopy(node)
    contract = fn.decorator_list.pop()
    args = {p.arg: ast.literal_eval(finding["counterexample"][p.arg]) for p in fn.args.args}
    # Run the original body in isolation. Do not import the repository module or its decorators.
    lines = ["import json", ast.unparse(fn), f"inputs = {args!r}", "out = {}"]
    def conditions(kind):
        calls = []
        for lam in _extract_predicates(contract, kind):
            params = ", ".join("result" if p.arg == "result" else f"inputs[{p.arg!r}]" for p in lam.args.args)
            calls.append(f"({ast.unparse(lam)})({params})")
        return " and ".join(calls) or "True"
    lines += ["try:", "    out['requires'] = bool(" + conditions("requires") + ")",
              f"    result = {fn.name}(**inputs)", "    out['result'] = result",
              "    out['ensures'] = bool(" + conditions("ensures") + ")",
              "except Exception as exc:", "    out['exception'] = type(exc).__name__", "print(json.dumps(out))"]
    started = time.monotonic()
    try:
        proc = governor.run([sys.executable, "-I", "-S", "-"], input="\n".join(lines), text=True,
                              capture_output=True, timeout=timeout_s, creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        runtime = json.loads(proc.stdout)
        if finding.get("obligation") == "division_safety":
            match = runtime.get("exception") == "ZeroDivisionError" and runtime.get("requires", True)
        else:
            expected = ast.literal_eval(finding["counterexample"]["result"])
            if isinstance(expected, tuple):
                expected = list(expected)
            match = runtime.get("requires") is True and runtime.get("ensures") is False and runtime.get("result") == expected
        return dict(status="CONFIRMED" if match else "MODEL_MISMATCH", inputs=args, runtime=runtime,
                    elapsed_ms=round(1000*(time.monotonic()-started), 2))
    except subprocess.TimeoutExpired:
        return dict(status="REPLAY_TIMEOUT", inputs=args)
    except (OSError, ValueError, SyntaxError) as exc:
        return dict(status="REPLAY_FAILED", reason=str(exc))
