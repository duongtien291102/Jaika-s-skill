"""Read-only Alpha 2 gate integration for operator-configured synthetic workspaces."""
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path, PurePosixPath
import re
from urllib.parse import urlsplit

MAX_MANIFEST = 64 * 1024
MAX_REPORT = 1024 * 1024
GATES = {"PASS", "FAIL", "INCOMPLETE", "NOT_EVALUATED", "NEEDS_REVIEW"}


def load_manifest(path, root):
    path = Path(path).resolve(strict=True)
    if path.is_relative_to(root):
        raise ValueError("Business protection manifest must be outside the editable workspace")
    with path.open("rb") as stream:
        data = stream.read(MAX_MANIFEST + 1)
    if len(data) > MAX_MANIFEST:
        raise ValueError("Business protection manifest exceeds limit")

    def unique(pairs):
        record = dict(pairs)
        if len(record) != len(pairs):
            raise ValueError("Duplicate key in protection manifest")
        return record

    payload = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique)
    if not isinstance(payload, dict) or set(payload) != {"version", "registry", "files"} or payload["version"] != 1:
        raise ValueError("Invalid business protection manifest")
    registry, files = payload["registry"], payload["files"]
    if not isinstance(files, dict) or not 1 <= len(files) <= 128 or not isinstance(registry, str) or registry not in files:
        raise ValueError("Business protection manifest omits its registry")
    for name, digest in files.items():
        rel = PurePosixPath(name)
        if (len(name) > 240 or not rel.parts or rel.is_absolute() or ".." in rel.parts
                or any(ch in name for ch in ":\\*?[]")
                or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
            raise ValueError("Invalid protected input")
    return registry, files


def validate_manifest(root, registry, files, snapshot):
    if any(snapshot.get(name) != sha for name, sha in files.items()):
        raise ValueError("Protected business inputs changed")
    with (root / registry).open("rb") as stream:
        data = stream.read(MAX_MANIFEST + 1)
    if len(data) > MAX_MANIFEST:
        raise ValueError("Business registry exceeds limit")
    doc = json.loads(data.decode("utf-8-sig"))
    if not isinstance(doc, dict) or doc.get("schema_version") != 2:
        raise ValueError("Business verification requires a v2 registry")
    try:
        refs = {r["spec"] for r in doc["rules"]} | {o["oracle"] for o in doc["obligations"]}
    except (KeyError, TypeError) as exc:
        raise ValueError("Malformed business registry") from exc
    if not refs.issubset(files):
        raise ValueError("Business protection manifest omits an oracle or specification")
    return refs | {registry}


def call_business_verify(base_url, root, registry, expected, timeout):
    try:
        url = urlsplit(base_url)
        if (url.scheme != "http" or url.hostname not in ("localhost", "127.0.0.1", "::1")
                or url.path not in ("", "/") or url.username or url.password or url.query or url.fragment):
            return None, "Business verification requires the local Rattel server"
        conn = HTTPConnection(url.hostname, url.port or 80, timeout=min(timeout, 250))
        try:
            conn.request("POST", "/api/v3/verify", json.dumps({"folder": str(root), "registry": registry,
                                                                  "privacy_mode": os.getenv("RATTEL_PRIVACY_MODE", "LOCAL_PRIVATE")}),
                         {"Content-Type": "application/json", "X-Requested-With": "fetch"})
            response = conn.getresponse()
            data = response.read(MAX_REPORT + 1)
            if response.status != 200 or len(data) > MAX_REPORT:
                return None, "Invalid business verification response"
        finally:
            conn.close()
        report = json.loads(data)
        if (not isinstance(report, dict) or report.get("schema_version") != 2
                or report.get("gate") not in GATES or not isinstance(report.get("rows"), list)):
            return None, "Unrecognized business verification report"
        inputs = report.get("input_sha256")
        if not isinstance(inputs, dict) or any(inputs.get(k) != v for k, v in expected.items()):
            return report, "Business report did not verify the protected input snapshot"
        return report, None
    except (ValueError, OSError, HTTPException):
        return None, "Local Rattel business verification unavailable"


def business_passed(report):
    if not report or report.get("gate") != "PASS" or report.get("stale") is not False:
        return False
    try:
        from rattel_verify.security import minimize
        if minimize(report) != report:
            return False
    except (ImportError, RecursionError, TypeError, ValueError):
        return False
    rows = report.get("rows", [])
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        return False
    required = [row for row in rows if row.get("required") is True and row.get("applicable") is True]
    return bool(required) and all(
        r.get("valid") is True and r.get("oracle_approved") is True
        and r.get("execution") == "COMPLETE" and r.get("verdict") == "VERIFIED"
        and (r.get("capability"), r.get("evidence_type")) in {
            ("smt", "FORMAL_PROOF"), ("pbt", "BOUNDED_TEST"), ("stateful", "BOUNDED_TEST"),
            ("http", "BOUNDED_TEST"), ("data_integrity", "BOUNDED_TEST"),
            ("authorization", "BOUNDED_TEST"), ("cross_service", "BOUNDED_TEST")}
        for r in required
    )
