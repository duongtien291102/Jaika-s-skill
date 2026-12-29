"""Local run history and normalized deduplication under ~/.rattel/results."""

from __future__ import annotations

import json
import difflib
import re
import time
from tempfile import NamedTemporaryFile
import unicodedata
from pathlib import Path
from typing import Any

from .security import mask_secrets

DEFAULT_HISTORY_DIR = Path.home() / ".rattel" / "results"
_TIMESTAMP_FILE_RE = re.compile(r"^\d+\.json$")


def normalize_finding_id(file_name: str, title: str) -> str:
    """Build a Unicode-safe deduplication key matching Rattel's NFC normalization."""
    norm = unicodedata.normalize("NFC", title).lower()
    cleaned = re.sub(r"[^\w]", "", norm, flags=re.UNICODE)
    return f"{file_name}|{cleaned}"


def save_report(report: dict[str, Any], history_dir: Path | None = None) -> Path:
    """Persist a verification report JSON into ~/.rattel/results/<ms>.json."""
    target_dir = history_dir or DEFAULT_HISTORY_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    ts_ms = int(time.time() * 1000)
    out_path = target_dir / f"{ts_ms}.json"
    while out_path.exists():
        ts_ms += 1
        out_path = target_dir / f"{ts_ms}.json"
    from .security import minimize
    out_path.write_text(json.dumps(minimize(report), ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path


def report_items(report_id: str, history_dir: Path | None = None) -> list[dict[str, str]]:
    """Read display fields from one saved report, including older masked logs."""
    if not re.fullmatch(r"[0-9]{1,20}", report_id):
        raise FileNotFoundError
    path = (history_dir or DEFAULT_HISTORY_DIR) / f"{report_id}.json"
    if path.is_symlink() or not path.is_file():
        raise FileNotFoundError
    report = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(report, dict):
        raise ValueError("Invalid report")
    items = report.get("items") or []
    if not isinstance(items, list):
        raise ValueError("Invalid report items")
    return [
        {key: mask_secrets(str(item.get(key) or "")) for key in ("kind", "scope", "title", "detail")}
        for item in items if isinstance(item, dict)
    ]


def diff_path(before_id: str, after_id: str) -> Path:
    if not all(re.fullmatch(r"[0-9]{1,20}", key) for key in (before_id, after_id)):
        raise ValueError("Invalid report pair")
    return DEFAULT_HISTORY_DIR / f"{before_id}-{after_id}.diff.json"


def save_pricing_diff(before_id, after_id, before, after, provenance):
    path = diff_path(before_id, after_id)
    from .security import safe_replay_payload
    if not all(safe_replay_payload(v) for v in (before, after, provenance)):
        raise ValueError("EVIDENCE_PRIVACY_REVIEW_REQUIRED")
    lines = list(difflib.unified_diff(mask_secrets(before).splitlines(), mask_secrets(after).splitlines(),
                                      n=1, lineterm=""))[2:]
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as out:
        json.dump({"file": "demo_pricing.py", "lines": lines, "source": provenance}, out, ensure_ascii=False)
    Path(out.name).replace(path)


def evidence_state(data):
    from .project_runner import inventory_project, tracked_inputs
    from .evidence import snapshot
    evidence = data.get("evidence") or {}
    recorded = evidence.get("file_sha256")
    if not isinstance(recorded, dict) or not data.get("root"):
        return "UNVERIFIED"
    root = Path(data["root"])
    if not root.is_dir():
        return "UNAVAILABLE"
    try:
        files, manifests, _ = inventory_project(root)
        current = snapshot(root, tracked_inputs(root, files, manifests))
        if current != recorded or None in recorded.values():
            return "STALE"
        spec = evidence.get("spec_sha256", {})
        for rel, expected in spec.items():
            if not expected or not (root / rel).resolve().is_relative_to(root.resolve()):
                return "UNVERIFIED"
            if snapshot(root, [rel]) != {rel: expected}:
                return "STALE"
        return "CURRENT"
    except (ValueError, OSError):
        return "UNAVAILABLE"


def list_reports(history_dir: Path | None = None, limit: int = 20) -> list[dict[str, Any]]:
    """Return compact summaries of the most recent saved verification reports."""
    target_dir = history_dir or DEFAULT_HISTORY_DIR
    if not target_dir.is_dir():
        return []
    files = sorted(
        (p for p in target_dir.iterdir() if p.is_file() and _TIMESTAMP_FILE_RE.match(p.name)),
        key=lambda p: p.name,
        reverse=True,
    )[:limit]
    summaries: list[dict[str, Any]] = []
    for item in files:
        try:
            data = json.loads(item.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        summaries.append({
            "id": item.stem,
            "evidence_state": evidence_state(data),
            "project": data.get("project", ""),
            "root": data.get("root", ""),
            "date": data.get("date", ""),
            "passed": bool(data.get("passed", False)),
            "test_status": data.get("test_status"),
            "contract_status": data.get("contract_status"),
            "fuzz_status": data.get("fuzz_status"),
            "pbt_status": data.get("pbt_status"),
            "source_fingerprint": (data.get("evidence") or {}).get("source_fingerprint"),
            "spec_hash": data.get("spec_hash"),
            "proof_status": (data.get("smt") or {}).get("status"),
            "proof_counts": (data.get("smt") or {}).get("counts"),
            "quality_gate": data.get("quality_gate"),
            "spec_evaluation": data.get("spec_evaluation"),
            "verification_status": data.get("verification_status"),
            "verification_level": data.get("verification_level"),
            "trivial_pass": bool(data.get("trivial_pass", False)),
            "source_files": int(data.get("source_files", 0)),
            "total_violations": int(data.get("total_violations", 0)),
            "elapsed_ms": data.get("elapsed_ms", 0),
        })
    return summaries


def load_seen_findings(root: str, history_dir: Path | None = None) -> set[str]:
    """Collect deduplication keys for previously reported findings on the same project root."""
    target_dir = history_dir or DEFAULT_HISTORY_DIR
    seen: set[str] = set()
    if not target_dir.is_dir():
        return seen
    for item in target_dir.iterdir():
        if not item.is_file() or not _TIMESTAMP_FILE_RE.match(item.name):
            continue
        try:
            data = json.loads(item.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if data.get("root") != root:
            continue
        for entry in data.get("items") or []:
            if not isinstance(entry, dict):
                continue
            title = str(entry.get("title") or "")
            file_name = str(entry.get("file") or "")
            if title:
                seen.add(normalize_finding_id(file_name, title))
    return seen
