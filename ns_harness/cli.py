"""CLI entrypoint for Carbon + Hydrogen token-saving Harness (`ns-harness`)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .backends import AntigravitySDKBackend, GeminiRESTBackend
from .policy import (
    ActiveScope,
    check_command,
    check_path_access,
    clear_active_scope,
    load_active_scope,
    load_policy,
    save_active_scope,
)
from .router import DualModelHarness
from .server import create_server, run_isolated_simulation
from .verifier import run_verification


def _configure_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def _cmd_verify(args: argparse.Namespace) -> int:
    report = run_verification(Path(args.workspace).resolve(), run_tests=not args.no_tests)
    if args.compact:
        print(report.compact_summary())
    else:
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    return 0 if report.passed else 1


def _cmd_scope(args: argparse.Namespace) -> int:
    root = Path(args.workspace).resolve()
    if args.action == "show":
        scope = load_active_scope(root)
        print(json.dumps(scope.to_dict(), ensure_ascii=False, indent=2) if scope else "No active scope set.")
        return 0
    if args.action == "clear":
        clear_active_scope(root)
        print("Cleared active scope.")
        return 0
    scope = ActiveScope(task=args.task or "Manual scope lock", allowed_paths=list(args.allow or []), invariants=list(args.invariant or []))
    path = save_active_scope(root, scope)
    print(f"Saved active scope to {path}: allowed_paths={scope.allowed_paths}")
    return 0


def _cmd_guard_path(args: argparse.Namespace) -> int:
    root = Path(args.workspace).resolve()
    decision, reason = check_path_access(args.path, root, load_policy(root), scope=load_active_scope(root), mode=args.mode)
    print(json.dumps({"decision": decision, "reason": reason}, ensure_ascii=False))
    return 0 if decision == "allow" else 1


def _cmd_guard_cmd(args: argparse.Namespace) -> int:
    root = Path(args.workspace).resolve()
    decision, reason = check_command(args.command_line, root, load_policy(root))
    print(json.dumps({"decision": decision, "reason": reason}, ensure_ascii=False))
    return 0 if decision == "allow" else 1


def _cmd_budget_demo(args: argparse.Namespace) -> int:
    result = run_isolated_simulation(args.scenario)
    print(f"=== Carbon + Hydrogen Budget Demo ({result['scenario']}) ===")
    for step in result["timeline"]:
        print(f"  [{step['index']}] {step['actor']:10s} | {step['phase']:20s} | {step['tokens_used']:5d} tok | {step['summary']}")
    led = result["ledger"]
    print("\n=== Token Ledger ===")
    print(f"  Carbon calls   : {led['carbon_calls']} ({led['carbon_total_tokens']:,} tokens)")
    print(f"  Hydrogen calls : {led['hydrogen_calls']} ({led['hydrogen_total_tokens']:,} tokens)")
    print(f"  Total tokens   : {led['total_tokens']:,} | 0-token checks: {led['zero_token_local_checks']}")
    print(f"  Est. savings   : {led['estimated_quota_savings_pct']:.1f}% vs all-Carbon")
    return 0 if result["success"] else 1


def _cmd_run(args: argparse.Namespace) -> int:
    root = Path(args.workspace).resolve()
    backend = AntigravitySDKBackend() if args.backend == "sdk" else GeminiRESTBackend()
    harness = DualModelHarness(root, backend)
    result = harness.run_task(args.task, run_tests=not args.no_tests)
    print(result.ledger.format_report())
    print(f"\nRESULT: {'PASS' if result.success else 'FAIL'} — {result.message}")
    return 0 if result.success else 1


def _cmd_serve(args: argparse.Namespace) -> int:
    server = create_server(host=args.host, port=args.port, workspace_root=Path(args.workspace).resolve())
    print(f"haness_be API server listening on http://{args.host}:{args.port} (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping haness_be server.")
    finally:
        server.server_close()
    return 0


def main(argv: list[str] | None = None) -> int:
    _configure_utf8()
    parser = argparse.ArgumentParser(prog="ns-harness", description="Carbon + Hydrogen token-saving Coding Agent Harness.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ver = sub.add_parser("verify", help="Chạy 4 cổng kiểm chứng 0-token.")
    p_ver.add_argument("--workspace", default=".")
    p_ver.add_argument("--compact", action="store_true")
    p_ver.add_argument("--no-tests", action="store_true")
    p_ver.set_defaults(func=_cmd_verify)

    p_scope = sub.add_parser("scope", help="Quản lý active_scope.json (blast radius).")
    p_scope.add_argument("action", choices=["set", "show", "clear"])
    p_scope.add_argument("--workspace", default=".")
    p_scope.add_argument("--task", default="")
    p_scope.add_argument("--allow", action="append", default=[])
    p_scope.add_argument("--invariant", action="append", default=[])
    p_scope.set_defaults(func=_cmd_scope)

    p_gp = sub.add_parser("guard-path", help="Kiểm tra quyền đọc/ghi đường dẫn (0 token).")
    p_gp.add_argument("path")
    p_gp.add_argument("--mode", choices=["read", "write"], default="write")
    p_gp.add_argument("--workspace", default=".")
    p_gp.set_defaults(func=_cmd_guard_path)

    p_gc = sub.add_parser("guard-cmd", help="Kiểm tra lệnh terminal (0 token).")
    p_gc.add_argument("command_line")
    p_gc.add_argument("--workspace", default=".")
    p_gc.set_defaults(func=_cmd_guard_cmd)

    p_demo = sub.add_parser("budget-demo", help="Mô phỏng luồng Carbon + Hydrogen tiết kiệm token.")
    p_demo.add_argument("--scenario", choices=["normal_fix", "carbon_escalation"], default="normal_fix")
    p_demo.set_defaults(func=_cmd_budget_demo)

    p_run = sub.add_parser("run", help="Chạy tác vụ thực tế với Gemini Carbon + Hydrogen.")
    p_run.add_argument("task")
    p_run.add_argument("--workspace", default=".")
    p_run.add_argument("--backend", choices=["rest", "sdk"], default="rest")
    p_run.add_argument("--no-tests", action="store_true")
    p_run.set_defaults(func=_cmd_run)

    p_srv = sub.add_parser("serve", help="Khởi động HTTP JSON API server cho haness_fe.")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8766)
    p_srv.add_argument("--workspace", default=".")
    p_srv.set_defaults(func=_cmd_serve)

    args = parser.parse_args(argv)
    return int(args.func(args))
