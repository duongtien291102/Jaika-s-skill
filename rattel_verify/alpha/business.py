"""Bounded PBT, stateful replay and invariant checks for reviewed Python fixtures."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import time

from .business_spec import boolean, bounded_data, evaluate, plan, trace
from .schema import INTEGRATION, canonical, need, read_input

BRIDGE = ("import sys; sys.path.insert(0,sys.argv[1]); "
          "from rattel_verify.alpha.business_bridge import main; raise SystemExit(main())")


class LimitReached(Exception):
    pass


class ChildFailure(Exception):
    def __init__(self, status, reason):
        self.status, self.reason = status, reason


@contextmanager
def target(root, fixture, fixture_hash):
    from ..project_runner import _build_safe_env
    from .runner import PACKAGE_ROOT

    path = root / fixture
    with subprocess.Popen([sys.executable, "-I", "-B", "-c", BRIDGE, PACKAGE_ROOT, str(path), fixture_hash],
                          cwd=sys.base_prefix, env=_build_safe_env(), stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as proc:
        def checked_exit():
            rc = proc.wait(timeout=1.5)
            if rc:
                status, reason = {
                    86: ("RESOURCE_LIMIT", "CHILD_MEMORY_ERROR"),
                    87: ("STALE", "FIXTURE_CHANGED"),
                }.get(rc, ("ERROR", "REQUIRED_CHILD_FAILED"))
                raise ChildFailure(status, reason)

        def invoke(state, case):
            wire = canonical({"state": state, "trace": case})
            need(len(wire) <= 32768, "Invocation exceeds limit")
            try:
                proc.stdin.write(wire + b"\n")
                proc.stdin.flush()
            except OSError:
                checked_exit()
                raise ChildFailure("ERROR", "CHILD_INPUT_CLOSED")
            raw = proc.stdout.readline(32769)
            if not raw:
                checked_exit()
                raise ChildFailure("ERROR", "CHILD_OUTPUT_MISSING")
            if len(raw) > 32768 or not raw.endswith(b"\n"):
                raise ChildFailure("RESOURCE_LIMIT", "CHILD_OUTPUT_LIMIT")
            rows = bounded_data(json.loads(raw))
            need(isinstance(rows, list) and len(rows) == len(case), "Trace output count mismatch")
            for row in rows:
                validate_observation(row)
            return rows

        try:
            yield invoke
            proc.stdin.close()
            checked_exit()
        finally:
            if proc.poll() is None:
                proc.kill()


def validate_observation(row):
    need(isinstance(row, dict) and set(row) == {"post", "result"} and isinstance(row["post"], dict),
         "Invalid observation")


def reference(spec, case):
    state = spec["initial"]
    observations = []
    for item in case:
        action = item["action"]
        ctx = {"pre": state, "args": item["args"], "initial": spec["initial"], "action": action}
        row = bounded_data(evaluate(spec["reference"][action], ctx))
        validate_observation(row)
        observations.append(row)
        state = row["post"]
    return observations


def compare(spec, case, expected, actual, checks):
    state = spec["initial"]
    for i, (item, want, got) in enumerate(zip(case, expected, actual), 1):
        ctx = {"pre": state, "args": item["args"], "initial": spec["initial"], "action": item["action"]}
        for inv in spec["invariants"]:
            if inv["phase"] == "post":
                ctx.update(post=got["post"], result=got["result"])
            else:
                ctx.pop("post", None)
                ctx.pop("result", None)
            if boolean(evaluate(inv["guard"], ctx)):
                checks[inv["id"]] += 1
                if not boolean(evaluate(inv["assertion"], ctx)):
                    return {"assertion": inv["id"], "step": i, "expected": want, "actual": got}
        comparison = spec.get("comparison", "state_and_result")
        if comparison == "state":
            want, got_view = want["post"], got["post"]
        else:
            got_view = got
        if comparison != "invariants" and canonical(want) != canonical(got_view):
            return {"assertion": "reference", "step": i, "expected": want, "actual": got_view}
        state = got["post"]
    return None


def quality(spec):
    for vector in spec["controls"]:
        case, positive, negative = vector["trace"], vector["expected"], vector["mutant"]
        if canonical(reference(spec, case)) != canonical(positive):
            return False
        for row in positive + negative:
            validate_observation(row)
        counts = {inv["id"]: 0 for inv in spec["invariants"]}
        if compare(spec, case, positive, positive, counts):
            return False
        failure = compare(spec, case, positive, negative, counts)
        if not failure or (failure["assertion"], failure["step"]) != (vector["assertion"], vector["step"]):
            return False
    return True


def run(request):
    root = Path(request["root"])
    spec_raw = read_input(root, request["oracle"])
    if (hashlib.sha256(spec_raw).hexdigest() != request["oracle_sha256"]
            or hashlib.sha256(read_input(root, request["fixture"])).hexdigest() != request["fixture_sha256"]):
        return {"execution": "STALE", "reason": "BUSINESS_INPUT_CHANGED"}
    spec = plan(json.loads(spec_raw.decode("utf-8-sig")), request["rule_id"])
    integrated = request["capability"] in INTEGRATION
    if integrated:
        from .integration import target as integration_target, validate
        manifest = validate(json.loads(read_input(root, request["fixture"]).decode("utf-8-sig")), spec["bindings"], spec)
        budget = [time.monotonic() + request["seconds"], 48 if request["deep"] else 24]
        open_target = lambda: integration_target(request, spec, manifest, budget)
    else:
        open_target = lambda: target(root, request["fixture"], request["fixture_sha256"])
    discovery = request["capability"] == "discovery"
    started = time.monotonic()
    if not discovery and not quality(spec):
        return {"execution": "NOT_RUN", "reason": "ORACLE_CONTROLS_FAILED"}
    try:
        with open_target() as invoke:
            if discovery:
                from .scenarios import expand
                cases = expand(spec.get("scenarios", []), spec["actions"], spec["max_steps"]) or spec["examples"][:1]
                counts = {"observed_steps": sum(len(invoke(spec["initial"], case)) for case in cases)}
                return {"type": "OBSERVED_TEST", "scope": {"counts": counts}}
            result = evaluate_cases(request, spec, invoke)
        if integrated:
            result.setdefault("scope", {}).setdefault("counts", {})["http_requests"] = (48 if request["deep"] else 24) - budget[1]
        if result.get("type") != "PENDING_COUNTEREXAMPLE":
            return result
        witness = result["witness"]
        case = witness["trace"]
        if time.monotonic() - started < request["seconds"] - .5:
            try:
                with open_target() as invoke:
                    counts = {inv["id"]: 0 for inv in spec["invariants"]}
                    replayed = compare(spec, case, reference(spec, case), invoke(spec["initial"], case), counts)
                if replayed is not None and canonical(replayed) == canonical({k: v for k, v in witness.items() if k != "trace"}):
                    if integrated:
                        result["scope"]["counts"]["http_requests"] = (48 if request["deep"] else 24) - budget[1]
                    return dict(result, type="BOUNDED_COUNTEREXAMPLE", verdict="VIOLATED", trace=case)
            except (ChildFailure, ValueError, OSError, subprocess.TimeoutExpired):
                pass
        return dict(result, execution="INCOMPLETE_REPLAY", type="UNCONFIRMED_FINDING",
                    reason="REPLAY_NOT_CONFIRMED")
    except ChildFailure as exc:
        return {"execution": exc.status, "reason": exc.reason}


def evaluate_cases(request, spec, invoke):
    from hypothesis import Phase, find, settings, strategies as st
    from hypothesis.errors import Flaky, NoSuchExample

    max_cases, max_attempts, max_steps, max_shrink = (150, 450, 24, 8) if request["deep"] else (50, 150, 12, 3)
    max_steps = min(max_steps, spec["max_steps"])
    if request["capability"] == "pbt":
        max_steps = 1
    coverage = {inv["id"]: 0 for inv in spec["invariants"]}
    attempts = 0
    cases = set()
    generated = set()
    failing = None
    found_at = None
    started = time.monotonic()

    def inspect(case, generated_case=False):
        nonlocal attempts, found_at, failing
        if attempts >= max_attempts - 1 or time.monotonic() - started >= request["seconds"] - .9:
            raise LimitReached
        if found_at is not None and time.monotonic() - found_at >= max_shrink:
            raise LimitReached
        trace(case, spec["actions"])
        need(len(case) <= max_steps, "Trace exceeds execution profile")
        attempts += 1
        actual = invoke(spec["initial"], case)
        failure = compare(spec, case, reference(spec, case), actual, coverage)
        key = canonical(case)
        if failure:
            found_at = found_at or time.monotonic()
            failing = (case, failure)
        else:
            cases.add(key)
            if generated_case:
                generated.add(key)
        return bool(failure)

    explicit_replay = request.get("trace")
    done = True
    try:
        if explicit_replay is not None:
            inspect(explicit_replay)
            return {"type": "BUSINESS_REPLAY", "replay_status": "MATCH" if failing else "MISMATCH",
                    "witness": failing[1] if failing else None}
        from .scenarios import expand
        scenarios = expand(spec.get("scenarios", []), spec["actions"], max_steps)
        mandatory = [*spec["examples"], *scenarios, *(v["trace"] for v in spec["controls"])]
        for case in {canonical(c): c for c in mandatory}.values():
            if inspect(case):
                break
        if not failing and request["capability"] not in INTEGRATION:
            actions = [st.fixed_dictionaries({"action": st.just(name), "args": st.fixed_dictionaries(
                       {key: st.sampled_from(values) for key, values in domains.items()})})
                       for name, domains in spec["actions"].items()]
            strategy = st.lists(st.one_of(*actions), min_size=1, max_size=max_steps)
            try:
                minimal = find(strategy, lambda case: inspect(case, generated_case=True),
                     settings=settings(max_examples=max(1, max_cases - attempts), deadline=None, database=None,
                                       phases=(Phase.generate, Phase.shrink)),
                     random=random.Random(request["seed"]))
                if failing is None or canonical(failing[0]) != canonical(minimal):
                    inspect(minimal)
            except NoSuchExample:
                pass
    except (Flaky, LimitReached):
        done = False
    counts = {"attempts": attempts, "distinct_cases": len(cases), "generated_cases": len(generated),
              "assertions": coverage, "quality_controls": len(spec["controls"])}
    scope = {"counts": counts, "limitations": ["Bounded synthetic cases; no formal proof"],
             "detail": "Comparison: " + spec.get("comparison", "state_and_result")}
    if failing:
        case, failure = failing
        return {"type": "PENDING_COUNTEREXAMPLE", "witness": dict(failure, trace=case), "scope": scope,
                "reason": None if done else "GENERATION_INCOMPLETE"}
    if not done:
        return {"execution": "RESOURCE_LIMIT", "type": "OBSERVED_TEST", "scope": scope,
                "reason": "GENERATION_BUDGET"}
    enough = (len(cases) >= spec["bindings"]["min_cases"] if request["capability"] in INTEGRATION
              else len(generated) >= spec["min_generated"])
    if not enough or not all(coverage.values()):
        return {"type": "OBSERVED_TEST", "scope": scope, "reason": "COVERAGE_FLOOR_NOT_MET"}
    return {"verdict": "VERIFIED", "type": "BOUNDED_TEST", "scope": scope}
