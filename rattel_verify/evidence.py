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
    hashes = {}
    for name in sorted(set(files)):
        try:
            with (root/name).open("rb") as stream:
                h = hashlib.sha256()
                for chunk in iter(lambda:stream.read(256*1024), b""):
                    h.update(chunk)
                hashes[name] = h.hexdigest()
        except OSError:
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
                source_fingerprint=digest(hashes), contract_fingerprint=digest([
                    (f["identity"], f["contract_hash"]) for f in functions]), configuration=config)


def generated_test_markers(root, files):
    for rel in files:
        with (root / rel).open("rb") as stream:
            marker = stream.readline(256).strip()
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


def apply_gate(report):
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
