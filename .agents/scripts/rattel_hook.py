#!/usr/bin/env python3
"""Antigravity Stop lifecycle hook that enforces Rattle AST contract checks."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _emit(payload: dict) -> int:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False))
    sys.stdout.flush()
    return 0


def main() -> int:
    try:
        raw = sys.stdin.read()
        event = json.loads(raw) if raw.strip() else {}
        if event.get("terminationReason") != "NO_TOOL_CALL":
            return _emit({"decision": "stop"})
        if event.get("continuationActive", False):
            return _emit({"decision": "stop"})

        from rattel_verify.contracts import verify_file_contracts_ast

        excluded = {".git", "__pycache__", ".venv", "venv", "build", "dist"}
        violations: list[str] = []
        for py_file in sorted(REPO_ROOT.rglob("*.py")):
            if any(part in excluded for part in py_file.parts):
                continue
            for v in verify_file_contracts_ast(py_file):
                rel = py_file.relative_to(REPO_ROOT).as_posix()
                violations.append(f"{rel}:L{v['lineno']} [{v['capability']}] {v['message']}")

        if violations:
            summary = "Rattle AST Gate failed:\n" + "\n".join(violations[:8])
            return _emit({"decision": "continue", "reason": summary[:1000]})
        return _emit({"decision": "stop"})
    except Exception:
        return _emit({"decision": "stop"})


if __name__ == "__main__":
    raise SystemExit(main())
