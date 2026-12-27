#!/usr/bin/env python3
"""Antigravity lifecycle hook runner (PreToolUse + Stop) for Carbon+Hydrogen Harness."""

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


def _handle_pre_tool(event: dict) -> dict:
    from ns_harness.policy import check_command, check_path_access, load_active_scope, load_policy

    policy = load_policy(REPO_ROOT)
    scope = load_active_scope(REPO_ROOT)
    tool_call = event.get("toolCall") or {}
    name = str(tool_call.get("name") or "")
    args = tool_call.get("args") or {}

    if name == "run_command":
        cmd = str(args.get("CommandLine") or args.get("command") or "")
        decision, reason = check_command(cmd, REPO_ROOT, policy)
        return {"decision": decision, "reason": reason} if decision != "allow" else {"decision": "allow"}

    target = args.get("TargetFile") or args.get("file_path") or args.get("path")
    if target:
        decision, reason = check_path_access(str(target), REPO_ROOT, policy, scope=scope, mode="write")
        return {"decision": decision, "reason": reason} if decision != "allow" else {"decision": "allow"}

    return {"decision": "allow"}


def _handle_stop(event: dict) -> dict:
    if event.get("terminationReason") != "NO_TOOL_CALL":
        return {"decision": "stop"}
    if event.get("continuationActive", False):
        return {"decision": "stop"}

    from ns_harness.policy import load_active_scope
    from ns_harness.verifier import _git_dirty_files, run_verification

    has_scope = load_active_scope(REPO_ROOT) is not None
    dirty_py = any(p.endswith(".py") for p in _git_dirty_files(REPO_ROOT))
    if not has_scope and not dirty_py:
        return {"decision": "stop"}

    report = run_verification(REPO_ROOT, run_tests=True)
    if not report.passed:
        return {"decision": "continue", "reason": report.compact_summary(1000)}
    return {"decision": "stop"}


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "pre-tool"
    try:
        raw = sys.stdin.read()
        event = json.loads(raw) if raw.strip() else {}
        if mode == "stop":
            return _emit(_handle_stop(event))
        return _emit(_handle_pre_tool(event))
    except Exception:
        return _emit({"decision": "stop"} if mode == "stop" else {"decision": "allow"})


if __name__ == "__main__":
    raise SystemExit(main())
