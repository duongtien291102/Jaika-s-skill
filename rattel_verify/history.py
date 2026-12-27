"""Local run history and normalized deduplication under ~/.rattel/results."""

from __future__ import annotations

import json
import re
import time
import unicodedata
from pathlib import Path
from typing import Any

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
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path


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
            "project": data.get("project", ""),
            "root": data.get("root", ""),
            "date": data.get("date", ""),
            "passed": bool(data.get("passed", False)),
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
