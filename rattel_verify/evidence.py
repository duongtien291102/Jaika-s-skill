"""Fingerprints identify observations; they are not signatures."""
import hashlib
import json
import sys
import importlib.metadata
from pathlib import Path
import subprocess
import uuid


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def snapshot(root, files):
    from .security import workspace_file
    hashes = {}
    for name in sorted(set(files)):
        try:
            with workspace_file(root, name).open("rb") as stream:
                h = hashlib.sha256()
                for chunk in iter(lambda:stream.read(256*1024), b""):
                    h.update(chunk)
                hashes[name] = h.hexdigest()
        except (OSError, ValueError):
            hashes[name] = None
    return hashes


def identity(root, hashes, functions, config):
    def git(*args):
        try:
            result = subprocess.run(["git","-c","core.fsmonitor=false","-c","core.untrackedCache=false","-C",str(root),*args], capture_output=True, timeout=4,
                                    encoding="utf8",errors="replace")
            return result.stdout.strip() if result.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired):
            return None
    return dict(run_id=uuid.uuid4().hex, project=str(root), engine_version="rattel-evidence/1",
                git_commit=git("rev-parse","HEAD"), working_tree=git("status","--porcelain","--untracked-files=normal"),
                source_fingerprint=digest(hashes), file_sha256=hashes, contract_fingerprint=digest([
                    (f["identity"], f["contract_hash"]) for f in functions]), configuration=config)


def generated_test_markers(root, files):
    from .security import workspace_file
    for rel in files:
        try:
            with workspace_file(root, rel).open("rb") as stream:
                marker = stream.readline(256).strip()
        except (OSError, ValueError):
            continue
        if marker in (b"# SMOKE_ONLY", b"// SMOKE_ONLY", b"# ORACLE_REVIEW_REQUIRED",
                      b"// ORACLE_REVIEW_REQUIRED") or b"Auto-generated 0-token AST test suite" in marker:
            yield rel


def gate(report):
    items = report.get("items", [])
    proof = report.get("smt", {}).get("status")
    test = report.get("test_status")
    if any(i["kind"]=="fail" for i in items) or proof=="COUNTEREXAMPLE":
        return "FAIL"
    if (report.get("generated_tests_pending_review") or report.get("incomplete_reason") or report.get("cancelled") or report.get("timed_out") or
        test in ("NOT_RUN","INCOMPLETE","TIMEOUT",None) or any(i["kind"] == "timeout" for i in items) or proof in ("INCOMPLETE","UNAVAILABLE") or
        any(i["kind"]=="skip" for i in items if i["scope"]=="command")):
        return "INCOMPLETE"
    return "PASS" if test=="PASS" else "FAIL"


def proof_scope(fn):
    fields = (("function", "Hàm"), ("verified_properties", "Thuộc tính đã chứng minh"),
              ("preconditions", "Điều kiện trước"), ("postconditions", "Điều kiện sau"),
              ("input_domain", "Miền đầu vào"), ("assumptions", "Giả định"),
              ("solver_result", "Solver"), ("unsupported_behaviors", "Ngoài mô hình"),
              ("counterexample", "Phản ví dụ"), ("limitations", "Giới hạn"))
    return "\n".join(label + ": " + json.dumps(fn[key], ensure_ascii=False)
                     for key, label in fields if fn.get(key) not in (None, [], {}, ""))


def apply_gate(report):
    items = report.get("items", [])
    def engine(scope):
        kinds = {item["kind"] for item in items if item.get("scope") == scope}
        if "fail" in kinds:
            return "FAIL"
        if "timeout" in kinds:
            return "TIMEOUT"
        if kinds == {"pass"}:
            return "PASS"
        return "INCOMPLETE" if kinds else "NOT_RUN"

    report["contract_status"] = engine("contract")
    if report.get("total_violations"):
        report["contract_status"] = "FAIL"
    elif report.get("spec_evaluation", {}).get("status") == "PROVEN":
        report["contract_status"] = "PROVEN"
    elif report.get("total_contracted_functions") and report["contract_status"] == "NOT_RUN":
        report["contract_status"] = "AST_ONLY"
    report["fuzz_status"] = engine("fuzz")
    report["pbt_status"] = engine("pbt")
    verdict = gate(report)
    report["quality_gate"] = verdict
    report["passed"] = verdict == "PASS"
    if verdict != "PASS":
        report["verification_level"] = verdict
    return verdict


def runner_versions(root, items):
    versions = {}
    for item in items:
        info = item.get("test_result") or {}
        runner = info.get("runner")
        if not runner or runner in versions:
            continue
        value = None
        if runner in ("unittest","python_unittest") and not getattr(sys,"frozen",False):
            value = sys.version.split()[0]
        if runner in ("jest","vitest","mocha"):
            try:
                value = json.loads((root/"node_modules"/runner/"package.json").read_text(encoding="utf8")).get("version")
            except (ValueError,OSError):
                pass
        versions[runner] = value
    return versions
