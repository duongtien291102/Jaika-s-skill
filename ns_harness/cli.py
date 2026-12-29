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
from .spec import SpecValidationError, load_spec
from .task_runner import (
    EXIT_ERROR,
    EXIT_PASSED,
    EXIT_VERIFY_FAILED,
    build_spec_template,
    call_rattel_contract_verify,
    list_workspace_specs,
    run_task,
)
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


def _cmd_run_task(args: argparse.Namespace) -> int:
    root = Path(args.workspace).resolve()
    if args.list_specs:
        items = list_workspace_specs(root)
        if args.format == "text":
            if not items:
                print(f"No specs found in {root / 'specs'}")
            for it in items:
                flag = "VALID" if it.get("valid") else f"INVALID ({it.get('error')})"
                print(f"  - {it['task_id']} | {flag}")
        else:
            print(json.dumps({"specs": items, "workspace_root": str(root)}, ensure_ascii=False))
        return EXIT_PASSED

    if not args.spec:
        print(json.dumps({"error": "Missing --spec <task_id> (or use --list-specs)."}), file=sys.stderr)
        return EXIT_ERROR

    def _on_event(event: str, payload: dict) -> None:
        if args.format == "jsonl":
            print(json.dumps({"event": event, "data": payload}, ensure_ascii=False), flush=True)
        elif args.verbose:
            print(f"[{event}] {json.dumps(payload, ensure_ascii=False)}", file=sys.stderr, flush=True)

    try:
        result = run_task(
            spec_id=args.spec,
            prompt=args.prompt or f"Execute task {args.spec}",
            workspace_root=root,
            rattel_url=args.rattel_url,
            use_demo=True if args.demo else None,
            call_rattel=not args.no_rattel,
            run_tests=not args.no_tests,
            keep_spec=args.keep_spec,
            timeout_s=args.timeout,
            on_event=_on_event if (args.verbose or args.format == "jsonl") else None,
        )
    except (SpecValidationError, ValueError, FileNotFoundError, OSError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return EXIT_ERROR

    if args.report_out:
        Path(args.report_out).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.format == "text":
        status = "PASS" if result["passed"] else "FAIL"
        led = result.get("ledger") or {}
        print(f"{status} | run_id={result['run_id']} | exit_code={result['exit_code']} | {result['duration_s']}s")
        print(f"  mode={result['mode']} | spec_hash={result['spec_hash'][:16]}...")
        verification = result.get("verify_report") or {}
        if verification.get("schema_version") == 2 and verification.get("gate"):
            statuses = sorted({r.get("execution", "UNKNOWN") for r in verification.get("rows", [])})
            print(f"  Rattel gate={verification['gate']} | execution={','.join(statuses)}")
        print(f"  integrity_ok={result['integrity']['passed']} | carbon={led.get('carbon_calls', 0)} hydrogen={led.get('hydrogen_calls', 0)}")
        if result.get("verify_error"):
            print(f"  verify_error={result['verify_error']}")
        if result.get("warning"):
            print(f"  WARNING: {result['warning']}")
    elif args.format == "json":
        print(json.dumps(result, ensure_ascii=False))
    return int(result["exit_code"])


def _cmd_verify_spec(args: argparse.Namespace) -> int:
    root = Path(args.workspace).resolve()
    spec_path = root / "specs" / f"{args.spec}.json"
    try:
        spec = load_spec(spec_path, root)
    except SpecValidationError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return EXIT_ERROR

    report, err = call_rattel_contract_verify(
        task_id=spec.task_id,
        spec_hash=spec.spec_hash,
        workspace_root=spec.workspace_root,
        rattel_url=args.rattel_url,
        run_tests=not args.no_tests,
        persist_history=True,
    )
    if err:
        print(json.dumps({"passed": False, "error": err, "spec_hash": spec.spec_hash}, ensure_ascii=False))
        return EXIT_ERROR
    print(json.dumps(report, ensure_ascii=False))
    return EXIT_PASSED if report and report.get("passed") else EXIT_VERIFY_FAILED


def _cmd_init_spec(args: argparse.Namespace) -> int:
    import re as _re

    if not _re.match(r"^[A-Za-z0-9_-]+$", args.task_id):
        print(json.dumps({"error": f"Invalid task_id: {args.task_id!r}"}), file=sys.stderr)
        return EXIT_ERROR
    root = Path(args.workspace).resolve()
    if not root.is_dir():
        print(json.dumps({"error": f"Workspace directory not found: {root}"}), file=sys.stderr)
        return EXIT_ERROR
    specs_dir = root / "specs"
    specs_dir.mkdir(parents=True, exist_ok=True)
    target = specs_dir / f"{args.task_id}.json"
    if target.exists() and not args.force:
        print(json.dumps({"error": f"Spec already exists: {target} (use --force to overwrite)"}), file=sys.stderr)
        return EXIT_ERROR
    tmpl = build_spec_template(args.task_id, root)
    target.write_text(json.dumps(tmpl, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"created": str(target), "task_id": args.task_id, "hint": f"git add specs/{args.task_id}.json"}, ensure_ascii=False))
    return EXIT_PASSED


def _cmd_gen_tests(args: argparse.Namespace) -> int:
    from .test_gen import generate_spec_tests

    root = Path(args.workspace).resolve()
    try:
        res = generate_spec_tests(
            spec_id=args.spec,
            workspace_root=root,
            mode=args.mode,
            prompt=args.prompt,
            lock_spec=not args.no_lock,
        )
    except (SpecValidationError, ValueError, FileNotFoundError, OSError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return EXIT_ERROR

    if args.format == "text":
        print(
            f"Generated {res['test_file']} | mode={res['mode']} | "
            f"functions={len(res['functions_covered'])} | spec_locked={res['spec_locked']} | "
            f"tokens={res['tokens_used']['carbon_total_tokens']}"
        )
        if res.get("warning"):
            print(f"  WARNING: {res['warning']}")
    else:
        print(json.dumps(res, ensure_ascii=False))
    return EXIT_PASSED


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

    p_rt = sub.add_parser("run-task", help="Chạy workflow Spec -> AI -> Integrity -> Rattle Verify (direct mode).")
    p_rt.add_argument("--list-specs", action="store_true")
    p_rt.add_argument("--spec", default="")
    p_rt.add_argument("--prompt", default="")
    p_rt.add_argument("--workspace", default=".")
    p_rt.add_argument("--rattel-url", default="http://127.0.0.1:8765")
    p_rt.add_argument("--demo", action="store_true")
    p_rt.add_argument("--no-rattel", action="store_true")
    p_rt.add_argument("--no-tests", action="store_true")
    p_rt.add_argument("--keep-spec", action="store_true")
    p_rt.add_argument("--timeout", type=int, default=900)
    p_rt.add_argument("--verbose", action="store_true")
    p_rt.add_argument("--format", choices=["json", "text", "jsonl"], default="json")
    p_rt.add_argument("--report-out", default="")
    p_rt.set_defaults(func=_cmd_run_task)

    p_vs = sub.add_parser("verify-spec", help="Chỉ verify spec qua rattel_be (không chạy AI).")
    p_vs.add_argument("--spec", required=True)
    p_vs.add_argument("--workspace", default=".")
    p_vs.add_argument("--rattel-url", default="http://127.0.0.1:8765")
    p_vs.add_argument("--no-tests", action="store_true")
    p_vs.set_defaults(func=_cmd_verify_spec)

    p_is = sub.add_parser("init-spec", help="Tạo file spec JSON mẫu trong <workspace>/specs/.")
    p_is.add_argument("--workspace", default=".")
    p_is.add_argument("--task-id", required=True)
    p_is.add_argument("--force", action="store_true")
    p_is.set_defaults(func=_cmd_init_spec)

    p_gt = sub.add_parser("gen-tests", help="Tự sinh unit test (AST 0-token hoặc Carbon tiết kiệm token) và khóa Spec.")
    p_gt.add_argument("--spec", required=True)
    p_gt.add_argument("--workspace", default=".")
    p_gt.add_argument("--mode", choices=["ast", "carbon"], default="ast")
    p_gt.add_argument("--prompt", default="")
    p_gt.add_argument("--no-lock", action="store_true")
    p_gt.add_argument("--format", choices=["json", "text"], default="json")
    p_gt.set_defaults(func=_cmd_gen_tests)

    p_srv = sub.add_parser("serve", help="Khởi động HTTP JSON API server cho haness_fe.")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8766)
    p_srv.add_argument("--workspace", default=".")
    p_srv.set_defaults(func=_cmd_serve)

    args = parser.parse_args(argv)
    return int(args.func(args))
