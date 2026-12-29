"""Non-vacuous gate and context-bound Evidence v2."""
import ast
import hashlib
import json
import os
from pathlib import Path
import platform
import sys
import time
import uuid

from .adapters import FoundationAdapter, package_version
from .schema import BUSINESS, INTEGRATION, canonical, digest, mapping_valid, need, read_input, record, validate

MAX_FILES = 500
PROFILE = {"STANDARD": 2048, "DEEP": 3072}


def authentic(evidence, context):
    if not isinstance(evidence, dict) or evidence.get("schema_version") != 2:
        return False
    signed = dict(evidence)
    checksum = signed.pop("artifact_sha256", None)
    try:
        return checksum == digest(signed) and evidence.get("context_fingerprint") == context
    except (ValueError, TypeError, RecursionError):
        return False


def qualifies(row):
    return (row.get("execution") == "COMPLETE" and row.get("valid") and row.get("oracle_approved")
            and (row.get("capability"), row.get("verdict"), row.get("evidence_type")) in {
                ("smt", "VERIFIED", "FORMAL_PROOF"), ("smt", "VIOLATED", "FORMAL_COUNTEREXAMPLE"),
                *((cap, "VERIFIED", "BOUNDED_TEST") for cap in {"pbt", "stateful", *INTEGRATION}),
                *((cap, "VIOLATED", "BOUNDED_COUNTEREXAMPLE") for cap in {"pbt", "stateful", *INTEGRATION})})


def gate(rows):
    applicable = [row for row in rows if row["applicable"]]
    required = [row for row in applicable if row["required"]]
    if any(qualifies(row) and row["verdict"] == "VIOLATED" for row in applicable):
        return "FAIL"
    if not required:
        return "NOT_EVALUATED"
    if all(qualifies(row) and row["verdict"] == "VERIFIED" for row in required):
        return "PASS"
    blockers = [row for row in required if not qualifies(row)]
    if any(row["execution"] in {"BLOCKED", "TIMEOUT", "CANCELLED", "RESOURCE_LIMIT",
                                "UNSUPPORTED", "ERROR", "STALE", "INCOMPLETE_REPLAY"} for row in blockers):
        return "INCOMPLETE"
    if any(not row["oracle_approved"] or row.get("reason") == "ORACLE_CONTROLS_FAILED" for row in required):
        return "NEEDS_REVIEW"
    if not any(row["execution"] == "COMPLETE" for row in applicable):
        return "NOT_EVALUATED"
    return "INCOMPLETE"


def read_json(root, path):
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            need(key not in result, "Duplicate JSON key")
            result[key] = value
        return result

    return json.loads(read_input(root, path).decode("utf-8-sig"), object_pairs_hook=unique_pairs)


def environment():
    deps = {name: package_version(name) for name in ("z3-solver", "hypothesis", "psutil")}
    return {"python": sys.version.split()[0], "platform": platform.platform(),
            "executable_sha256": hashlib.sha256(Path(sys.executable).read_bytes()).hexdigest(), "deps": deps}


def hashes(root, files):
    from ..security import mask_secrets
    need(len(files) <= MAX_FILES, "Project inputs exceed Alpha limits")
    data = {}
    size = 0
    for file in sorted(files):
        need(mask_secrets(file) == file, "Sensitive input path")
        content = read_input(root, file)
        size += len(content)
        need(size <= 32 * 1024 * 1024, "Project snapshot exceeds Alpha limit")
        data[file] = hashlib.sha256(content).hexdigest()
    return data


def input_files(root, extras):
    from ..project_runner import inventory_project, tracked_inputs
    files, manifests, _ = inventory_project(root)
    return set(tracked_inputs(root, files, manifests)).union(extras)


def validate_oracle(oracle):
    record(oracle, "approval target requires ensures")
    from .schema import approval
    approval(oracle["approval"])
    need(isinstance(oracle["target"], str) and oracle["target"].isidentifier(), "Invalid target")
    for name in ("requires", "ensures"):
        expr = oracle[name]
        if name == "requires" and expr is None:
            continue
        need(isinstance(expr, str) and len(expr) <= 512, "Invalid oracle predicate")
        try:
            tree = ast.parse(expr, mode="eval")
        except SyntaxError as exc:
            raise ValueError("Invalid oracle syntax") from exc
        need(isinstance(tree.body, ast.Lambda), "Expected lambda contract predicate")


def approval_pin(rule, ob, files):
    return digest({"rule_revision": rule["revision_hash"], "spec": files[rule["spec"]],
                   "oracle": files[ob["oracle"]], "fixture": files[ob["fixture"]]})


def prepare(root, registry_path):
    document = read_json(root, registry_path)
    record(document, "schema_version mode rules obligations")
    need(document["mode"] == "synthetic", "Only synthetic fixtures may be scheduled")
    rules, ordered = validate({k: v for k, v in document.items() if k != "mode"})
    details = {}
    allowed = os.getenv("RATTEL_BUSINESS_APPROVALS", "").split(",")
    fixtures = os.getenv("RATTEL_BUSINESS_FIXTURES", "").split(",")
    permitted = {}
    extras = {registry_path}
    for ob in ordered:
        rule = rules[(ob["rule"], ob["version"])]
        spec = rule["spec"]
        extras.update((spec, ob["fixture"], ob["oracle"]))
        oracle = read_json(root, ob["oracle"])
        if ob["capability"] in BUSINESS:
            from .business_spec import plan
            plan(oracle, rule["id"])
            if ob["capability"] in INTEGRATION:
                from .integration import validate as validate_integration
                need(oracle["schema_version"] == 2, "Expected STS integration binding")
                validate_integration(read_json(root, ob["fixture"]), oracle["bindings"], oracle)
            else:
                need(oracle["schema_version"] == 1 and ob["fixture"].endswith(".py"),
                     "Expected Python business fixture")
        else:
            validate_oracle(oracle)
        source = read_json(root, spec)
        details[ob["id"]] = (spec, oracle, source, rule)
    files = hashes(root, input_files(root, extras))
    need(digest(document) == digest(read_json(root, registry_path)), "Registry changed during planning")
    for ob in ordered:
        spec, oracle, source, rule = details[ob["id"]]
        need(files[spec] == rule["spec_hash"], "Specification hash mismatch")
        need(digest(source) == digest(read_json(root, spec)), "Specification changed during planning")
        if ob["capability"] in BUSINESS:
            mapping = {"fixture": ob["fixture"], "oracle": ob["oracle"], "oracle_sha256": files[ob["oracle"]]}
            rules_by_id = source.get("rules") if isinstance(source, dict) else None
            revisions = rules_by_id.get(rule["id"], {}) if isinstance(rules_by_id, dict) else {}
            approved = (isinstance(revisions, dict) and revisions.get(str(rule["version"])) == mapping
                        and rule["approval"]["state"] == "APPROVED"
                        and rule["provenance"] in ("USER_CONFIRMED", "SPEC_DERIVED")
                        and not rule["assumptions"] and not rule["exceptions"]
                        and approval_pin(rule, ob, files) in allowed)
            permitted[ob["id"]] = approved or (ob["capability"] == "discovery" and files[ob["fixture"]] in fixtures)
        else:
            approved = mapping_valid(rule, ob, oracle, source, files[ob["fixture"]])
        details[ob["id"]] = (spec, oracle, approved, rule)
        need(digest(oracle) == digest(read_json(root, ob["oracle"])), "Oracle changed during planning")
    need(files == hashes(root, input_files(root, extras)), "Inputs changed during planning")
    return ordered, details, extras, files, permitted


def run(root, registry_path, *, profile="STANDARD", seed=42, require_job=False, cancelled=lambda: False,
        progress=lambda event, payload: None, adapter=None, replay=None, requested_privacy=None):
    from .. import governor
    from ..trust import ISOLATION_REQUIRED, reviewed_callable, trusted_project
    from ..security import mask_secrets, minimize, privacy_mode, safe_replay_payload
    try:
        selected_privacy = privacy_mode(requested_privacy)
    except (ValueError, ImportError):
        return {"schema_version": 2, "gate": "INCOMPLETE", "execution": "BLOCKED",
                "reason": "PRIVACY_POLICY_INVALID", "rows": []}

    need(isinstance(profile, str) and profile in PROFILE and type(seed) is int and 0 <= seed <= 2**32 - 1
         and type(require_job) is bool, "Invalid execution options")
    root = Path(root).resolve(strict=True)
    need(root.is_dir() and isinstance(registry_path, str), "Invalid registry or workspace")
    adapter = adapter or FoundationAdapter()
    input_registry = read_json(root, registry_path)
    business = isinstance(input_registry, dict) and input_registry.get("schema_version") == 2
    run_seconds = (240 if profile == "DEEP" else 120) if business else 300
    if replay is not None:
        need(business and isinstance(replay, dict) and len(canonical(replay)) <= 64000, "Invalid replay evidence")
        if not all(safe_replay_payload(replay.get(key)) for key in ("witness", "replay")):
            return {"schema_version": 2, "gate": "INCOMPLETE", "execution": "BLOCKED",
                    "reason": "EVIDENCE_PRIVACY_REVIEW_REQUIRED", "rows": []}
    started = time.monotonic()
    run_id = uuid.uuid4().hex
    while not governor.slot.acquire(timeout=.05):
        if cancelled() or time.monotonic() - started >= run_seconds:
            return {"schema_version": 2, "run_id": run_id, "rows": [], "gate": "INCOMPLETE",
                    "execution": "CANCELLED" if cancelled() else "TIMEOUT"}
    try:
        ordered, details, extras, files, permitted = prepare(root, registry_path)
        need(digest(input_registry) == digest(read_json(root, registry_path)), "Registry changed before dispatch")
        caps = adapter.discover(root)
        env = environment()
        env["privacy_mode"] = selected_privacy
        memory = PROFILE[profile] * 1024**2
        if governor.psutil:
            memory = min(memory, int(governor.psutil.virtual_memory().available * .75))
        if business:
            env["business_policy"] = permitted
            env["project_trusted"] = trusted_project(root)
        context = digest({"files": files, "environment": env, "adapter": adapter.version,
                          "profile": profile, "require_job": require_job})
        if replay is not None:
            if not authentic(replay, context):
                return {"schema_version": 2, "gate": "INCOMPLETE", "execution": "STALE",
                        "run_id": run_id, "context_fingerprint": context, "rows": []}
            ordered = [ob for ob in ordered if ob["id"] == replay.get("obligation_id")]
            need(len(ordered) == 1 and replay.get("evidence_type") == "BOUNDED_COUNTEREXAMPLE"
                 and replay.get("valid") and replay.get("verdict") == "VIOLATED"
                 and isinstance(replay.get("replay"), dict), "Replay requires a confirmed business finding")
        progress("started", {"run_id": run_id, "context_fingerprint": context, "count": len(ordered)})
        results = {}
        witness_budget = 512 * 1024
        for ob in ordered:
            key = ob["id"]
            spec, oracle, approved, rule = details[key]
            cap = ob["capability"]
            seconds = min(ob["budget"]["seconds"], run_seconds - (time.monotonic() - started))
            if cap in BUSINESS:
                seconds = min(seconds, 30 if profile == "DEEP" else 15)
            result, metrics = {}, {}
            status = "NOT_RUN"
            if not ob["applicable"]:
                result = {"reason": "NOT_APPLICABLE"}
            elif cancelled():
                status = "CANCELLED"
            elif seconds <= 0:
                status = "TIMEOUT"
            elif replay is None and any(not qualifies(results[x]) or results[x]["verdict"] != "VERIFIED" for x in ob["dependencies"]):
                status, result = "BLOCKED", {"reason": "DEPENDENCY_UNSATISFIED"}
            elif not caps.get(ob["capability"]):
                status, result = "BLOCKED", {"reason": "CAPABILITY_UNAVAILABLE"}
            elif memory < 128 * 1024**2:
                status, result = "BLOCKED", {"reason": "AVAILABLE_MEMORY_TOO_LOW"}
            elif cap in INTEGRATION and selected_privacy != "SYNTHETIC_TEST":
                status, result = "BLOCKED", {"reason": "PRIVACY_MODE_BLOCKED"}
            elif cap in {"unittest", "fuzz", *BUSINESS} and not trusted_project(root):
                status, result = "BLOCKED", {"reason": "UNTRUSTED_PROJECT"}
            elif not approved and ob["capability"] in ("smt", "unittest", "fuzz"):
                result = {"reason": "ORACLE_NEEDS_REVIEW"}
            elif cap in BUSINESS and not permitted[key]:
                result = {"reason": "ORACLE_NEEDS_REVIEW"}
            elif cap in ("unittest", "fuzz") or (
                    cap in BUSINESS and cap not in INTEGRATION and not reviewed_callable(files[ob["fixture"]])):
                status, result = "BLOCKED", {"reason": ISOLATION_REQUIRED}
            else:
                if cap in BUSINESS:
                    plan = {"root": str(root), "capability": cap, "fixture": ob["fixture"], "oracle": ob["oracle"],
                            "rule_id": rule["id"], "oracle_sha256": files[ob["oracle"]], "seed": seed,
                            "deep": profile == "DEEP", "seconds": seconds, "privacy_mode": selected_privacy}
                    if replay is not None:
                        from .business_spec import trace
                        plan["trace"] = trace(replay["replay"].get("trace"), oracle["actions"])
                else:
                    plan = adapter.plan(root, ob, oracle, seed)
                plan["fixture_sha256"] = files[ob["fixture"]]
                if replay is None:
                    status, result, metrics = adapter.execute(plan, seconds, memory, cancelled, require_job)
                else:
                    status, result, metrics = adapter.replay(plan, seconds, memory, cancelled)
                if status == "COMPLETE":
                    status = result.get("execution", status)
            if cap != "smt" and (result.get("type") in ("FORMAL_PROOF", "FORMAL_COUNTEREXAMPLE")
                    or cap not in {"pbt", "stateful", *INTEGRATION} and result.get("verdict") in ("VERIFIED", "VIOLATED")):
                status, result = "ERROR", {"reason": "UNEXPECTED_ADAPTER_EVIDENCE"}
            if any(not safe_replay_payload(result[k]) for k in ("witness", "trace") if result.get(k) is not None):
                status, result = "BLOCKED", {"reason": "EVIDENCE_PRIVACY_REVIEW_REQUIRED"}
            scope, witness = adapter.finalize(result)
            descriptor = {"status": "UNSUPPORTED", "seed": seed}
            if cap in BUSINESS:
                raw = result.get("witness")
                if raw is not None:
                    serialized = canonical(raw).decode("utf-8")
                    witness_size = len(serialized)
                    if witness_size <= min(16384, witness_budget) and minimize(raw) == raw:
                        witness_budget -= witness_size
                        witness = raw
                    else:
                        status, result, witness = "BLOCKED", {"reason": "WITNESS_REDACTED_OR_TOO_LARGE"}, None
                if "trace" in result:
                    descriptor = {"status": "READY", "seed": seed, "trace": result["trace"]}
                if replay is not None:
                    observed = result.get("replay_status")
                    if observed == "MATCH":
                        expected_witness = replay.get("witness")
                        observed = "MATCH" if isinstance(raw, dict) and isinstance(expected_witness, dict) and all(
                            raw.get(k) == expected_witness.get(k) for k in
                            ("assertion", "step", "expected", "actual")
                        ) else "MISMATCH"
                    descriptor = {"status": observed or status, "seed": seed}
            results[key] = {"schema_version": 2, "run_id": run_id, "obligation_id": key, "context_fingerprint": context,
                            "required": ob["required"], "applicable": ob["applicable"],
                            "rule_id": rule["id"], "rule_version": rule["version"], "capability": ob["capability"],
                            "dependencies": ob["dependencies"], "execution_budget": ob["budget"],
                            "applicability_reason": mask_secrets(ob["reason"])[:240], "oracle_approved": approved,
                            "rule_revision": rule["revision_hash"], "spec_sha256": files[spec],
                            "oracle_sha256": files[ob["oracle"]], "fixture_sha256": files[ob["fixture"]],
                            "adapter_version": adapter.version, "environment_fingerprint": digest(env),
                            "execution": status, "verdict": result.get("verdict", "UNVERIFIED") if status == "COMPLETE" else "UNVERIFIED",
                            "evidence_type": result.get("type", "NONE"), "scope": scope, "witness": witness,
                            "replay": descriptor, "resources": metrics,
                            "reason": result.get("reason"), "valid": True}
            if cap in INTEGRATION:
                from .integration import CLAIMS
                claims = [CLAIMS[2]]
                if status == "COMPLETE":
                    claims.insert(0, CLAIMS[0])
                    if cap == "data_integrity":
                        claims.insert(1, CLAIMS[1])
                results[key]["claims"] = claims
            results[key] = minimize(results[key])
            progress("obligation", {"obligation_id": key, "execution": status})
        try:
            current = environment()
            stale = files != hashes(root, input_files(root, extras)) or any(env[k] != v for k, v in current.items())
            if business:
                stale = stale or permitted != prepare(root, registry_path)[4] or env["project_trusted"] != trusted_project(root)
        except (OSError, ValueError):
            stale = True
        for row in results.values():
            if stale:
                row.update(execution="STALE", verdict="UNVERIFIED", valid=False)
            row["artifact_sha256"] = digest(row)
        rows = list(results.values())
        return {"schema_version": 2, "run_id": run_id, "context_fingerprint": context, "input_sha256": files,
                "environment": env, "rows": rows, "gate": gate(rows) if replay is None else "NOT_EVALUATED", "seed": seed, "stale": stale,
                "memory_budget_bytes": memory, "elapsed_ms": round((time.monotonic() - started) * 1000)}
    finally:
        governor.slot.release()
