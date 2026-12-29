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
from .schema import digest, mapping_valid, need, read_input, record, validate

MAX_FILES = 500
PROFILE = {"STANDARD": 2048, "DEEP": 3072}


def authentic(evidence, context):
    if not isinstance(evidence, dict) or evidence.get("schema_version") != 2:
        return False
    signed = dict(evidence)
    checksum = signed.pop("artifact_sha256", None)
    return checksum == digest(signed) and evidence.get("context_fingerprint") == context


def qualifies(row):
    return (row.get("execution") == "COMPLETE" and row.get("valid") and row.get("oracle_approved")
            and row.get("capability") == "smt"
            and (row.get("verdict"), row.get("evidence_type")) in {
                ("VERIFIED", "FORMAL_PROOF"), ("VIOLATED", "FORMAL_COUNTEREXAMPLE")})


def gate(rows):
    applicable = [row for row in rows if row["applicable"]]
    required = [row for row in applicable if row["required"]]
    if any(qualifies(row) and row["verdict"] == "VIOLATED" for row in applicable):
        return "FAIL"
    if required and all(qualifies(row) and row["verdict"] == "VERIFIED" for row in required):
        return "PASS"
    blockers = [row for row in required if not qualifies(row)]
    if any(row["execution"] in {"BLOCKED", "TIMEOUT", "CANCELLED", "RESOURCE_LIMIT",
                                "UNSUPPORTED", "ERROR", "STALE"} for row in blockers):
        return "INCOMPLETE"
    if any(not row["oracle_approved"] for row in applicable):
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


def prepare(root, registry_path):
    document = read_json(root, registry_path)
    record(document, "schema_version mode rules obligations")
    need(document["mode"] == "synthetic", "Only synthetic fixtures may be scheduled")
    rules, ordered = validate({k: v for k, v in document.items() if k != "mode"})
    details = {}
    extras = {registry_path}
    for ob in ordered:
        rule = rules[(ob["rule"], ob["version"])]
        spec = rule["spec"]
        extras.update((spec, ob["fixture"], ob["oracle"]))
        oracle = read_json(root, ob["oracle"])
        validate_oracle(oracle)
        source = read_json(root, spec)
        details[ob["id"]] = (spec, oracle, source, rule)
    files = hashes(root, input_files(root, extras))
    need(digest(document) == digest(read_json(root, registry_path)), "Registry changed during planning")
    for ob in ordered:
        spec, oracle, source, rule = details[ob["id"]]
        need(files[spec] == rule["spec_hash"], "Specification hash mismatch")
        need(digest(source) == digest(read_json(root, spec)), "Specification changed during planning")
        approved = mapping_valid(rule, ob, oracle, source, files[ob["fixture"]])
        details[ob["id"]] = (spec, oracle, approved, rule)
        need(digest(oracle) == digest(read_json(root, ob["oracle"])), "Oracle changed during planning")
    need(files == hashes(root, input_files(root, extras)), "Inputs changed during planning")
    return ordered, details, extras, files


def run(root, registry_path, *, profile="STANDARD", seed=42, require_job=False, cancelled=lambda: False,
        progress=lambda event, payload: None, adapter=None):
    from .. import governor
    from ..trust import trusted_project
    from ..security import mask_secrets

    need(isinstance(profile, str) and profile in PROFILE and type(seed) is int and 0 <= seed <= 2**32 - 1
         and type(require_job) is bool, "Invalid execution options")
    root = Path(root).resolve(strict=True)
    need(root.is_dir() and isinstance(registry_path, str), "Invalid registry or workspace")
    adapter = adapter or FoundationAdapter()
    started = time.monotonic()
    run_id = uuid.uuid4().hex
    while not governor.slot.acquire(timeout=.05):
        if cancelled() or time.monotonic() - started >= 300:
            return {"schema_version": 2, "run_id": run_id, "rows": [], "gate": "INCOMPLETE",
                    "execution": "CANCELLED" if cancelled() else "TIMEOUT"}
    try:
        ordered, details, extras, files = prepare(root, registry_path)
        caps = adapter.discover(root)
        env = environment()
        memory = PROFILE[profile] * 1024**2
        if governor.psutil:
            memory = min(memory, int(governor.psutil.virtual_memory().available * .75))
        context = digest({"files": files, "environment": env, "adapter": adapter.version,
                          "profile": profile, "require_job": require_job})
        progress("started", {"run_id": run_id, "context_fingerprint": context, "count": len(ordered)})
        results = {}
        for ob in ordered:
            key = ob["id"]
            spec, oracle, approved, rule = details[key]
            seconds = min(ob["budget"]["seconds"], 300 - (time.monotonic() - started))
            result, metrics = {}, {}
            status = "NOT_RUN"
            if not ob["applicable"]:
                result = {"reason": "NOT_APPLICABLE"}
            elif cancelled():
                status = "CANCELLED"
            elif seconds <= 0:
                status = "TIMEOUT"
            elif any(not qualifies(results[x]) or results[x]["verdict"] != "VERIFIED" for x in ob["dependencies"]):
                status, result = "BLOCKED", {"reason": "DEPENDENCY_UNSATISFIED"}
            elif not caps.get(ob["capability"]):
                status, result = "BLOCKED", {"reason": "CAPABILITY_UNAVAILABLE"}
            elif memory < 128 * 1024**2:
                status, result = "BLOCKED", {"reason": "AVAILABLE_MEMORY_TOO_LOW"}
            elif ob["capability"] in ("unittest", "fuzz") and not trusted_project(root):
                status, result = "BLOCKED", {"reason": "UNTRUSTED_PROJECT"}
            elif not approved and ob["capability"] in ("smt", "unittest", "fuzz"):
                result = {"reason": "ORACLE_NEEDS_REVIEW"}
            else:
                plan = adapter.plan(root, ob, oracle, seed)
                plan["fixture_sha256"] = files[ob["fixture"]]
                status, result, metrics = adapter.execute(plan, seconds, memory, cancelled, require_job)
                if status == "COMPLETE":
                    status = result.get("execution", status)
            if ob["capability"] != "smt" and (result.get("verdict") in ("VERIFIED", "VIOLATED")
                  or result.get("type") in ("FORMAL_PROOF", "FORMAL_COUNTEREXAMPLE")):
                status, result = "ERROR", {"reason": "UNEXPECTED_ADAPTER_EVIDENCE"}
            scope, witness = adapter.finalize(result)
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
                            "replay": {"status": "UNSUPPORTED", "seed": seed}, "resources": metrics,
                            "reason": result.get("reason"), "valid": True}
            progress("obligation", {"obligation_id": key, "execution": status})
        try:
            stale = files != hashes(root, input_files(root, extras)) or env != environment()
        except (OSError, ValueError):
            stale = True
        for row in results.values():
            if stale:
                row.update(execution="STALE", verdict="UNVERIFIED", valid=False)
            row["artifact_sha256"] = digest(row)
        rows = list(results.values())
        return {"schema_version": 2, "run_id": run_id, "context_fingerprint": context, "input_sha256": files,
                "environment": env, "rows": rows, "gate": gate(rows), "seed": seed, "stale": stale,
                "memory_budget_bytes": memory, "elapsed_ms": round((time.monotonic() - started) * 1000)}
    finally:
        governor.slot.release()
