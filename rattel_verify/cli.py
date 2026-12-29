"""CLI entrypoint for Rattle-style contract verification and API server."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .contracts import ContractViolationError, contract, verify_file_contracts_ast, verify_source_contracts_ast
from .server import create_server


def _configure_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def _collect_py_files(paths: list[str]) -> list[Path]:
    from .project_runner import inventory_project
    from .security import linked, workspace_file

    collected: list[Path] = []
    targets = [Path(p).absolute() for p in paths] if paths else [Path.cwd()]
    for target in targets:
        if linked(target):
            continue
        if target.is_file() and target.suffix == ".py":
            try:
                source_root = Path(target.anchor)
                collected.append(workspace_file(source_root, target.relative_to(source_root).as_posix()))
            except ValueError:
                continue
        elif target.is_dir():
            sources, _, _ = inventory_project(target)
            collected.extend(target / name for name in sources if name.endswith(".py"))
    return collected


def _cmd_check(args: argparse.Namespace) -> int:
    files = _collect_py_files(args.paths)
    if not files:
        print("INCOMPLETE: no eligible Python source files")
        return 2
    from .security import mask_secrets
    total_violations = 0
    for py_file in files:
        violations = verify_file_contracts_ast(py_file)
        if violations:
            total_violations += len(violations)
            print(f"FAIL {py_file}:")
            for v in violations:
                print(mask_secrets(f"  L{v['lineno']} [{v['capability']}] {v['message']}"))
    if total_violations:
        print(f"\nRattle AST Check FAILED: {total_violations} violation(s) across {len(files)} file(s).")
        return 1
    print(f"Rattle AST Check: 0 matched violations across {len(files)} file(s).")
    return 0


def _cmd_demo(_: argparse.Namespace) -> int:
    print("=== Rattle-Style Negative-Space Contract Demo (0 LLM Tokens) ===")

    @contract(
        requires=[lambda balance, amount: balance >= 0 and amount > 0],
        ensures=[lambda result, balance, amount: result == balance + amount],
        forbids=("network", "subprocess", "filesystem_write", "eval"),
    )
    def deposit(balance: int, amount: int) -> int:
        return balance + amount

    print(f"1. Valid call deposit(100, 50) -> {deposit(100, 50)} [PASS]")
    try:
        deposit(100, -10)
    except ContractViolationError as exc:
        print(f"2. Precondition blocked deposit(100, -10): {exc} [CAUGHT]")

    leaky_snippet = (
        "import socket\n"
        "from rattel_verify import contract\n"
        "@contract(forbids=('network',))\n"
        "def pure_hash(data):\n"
        "    return socket.socket()\n"
    )
    ast_report = verify_source_contracts_ast(leaky_snippet, filename="leaky_demo.py")
    print(f"3. Static AST Prover detected {len(ast_report['violations'])} violation(s) in leaky_demo.py:")
    for v in ast_report["violations"]:
        print(f"   - L{v['lineno']} [{v['capability']}] {v['message']}")
    return 0


def _cmd_inspect(args: argparse.Namespace) -> int:
    import json
    from .project_runner import inspect_project

    report = inspect_project(
        args.folder, profile=args.profile, trusted_replay=args.trusted_replay,
        budget=json.loads(args.budget) if args.budget else None,
        run_tests=not args.no_tests,
        **({"run_fuzz": args.fuzz} if args.fuzz is not None else {}),
        fuzz_cases=int(args.fuzz_cases),
        fuzz_seed=int(args.fuzz_seed),
        persist_history=not args.no_history,
    )
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(
            f"Project: {report['project']} | {report['quality_gate']} | "
            f"Tests: {report['test_status']} | Contract: {report.get('contract_status','NOT_RUN')} | Fuzz: {report.get('fuzz_status','NOT_RUN')} | PBT: {report.get('pbt_status','NOT_RUN')} | Z3: {report['smt']['status']} | {report['source_files']} files | {len(report['excluded_sensitive'])} sensitive excluded | "
            f"{report['total_violations']} contract violations | {report['elapsed_ms']} ms"
        )
        for item in report["items"]:
            print(f"  [{item['kind'].upper()}] {item['title']} — {item['detail'].splitlines()[0][:140]}")
    return {"PASS":0, "FAIL":1, "INCOMPLETE":2}[report["quality_gate"]]


def _cmd_fuzz(args: argparse.Namespace) -> int:
    import json
    from .fuzzer import fuzz_project

    from .trust import trusted_project
    if not trusted_project(args.folder):
        print("INCOMPLETE: untrusted project", file=sys.stderr)
        return 2
    from .security import minimize
    try:
        report = minimize(fuzz_project(args.folder, max_cases=int(args.cases), seed=int(args.seed)))
    except PermissionError:
        from .trust import ISOLATION_REQUIRED
        if args.json:
            print(json.dumps({"status": "BLOCKED", "passed": False, "reason": ISOLATION_REQUIRED}))
        else:
            print(ISOLATION_REQUIRED, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if report["passed"] else "FAIL"
        print(
            f"Rattel Auto-Fuzz (0-token): {status} | targets={report['targets_tested']}/{report['targets_discovered']} | "
            f"cases={report['total_cases_run']} (pass={report['passed_cases']}, precond_skip={report['precondition_filtered']}, "
            f"handled={report['handled_rejections']}) | {report['elapsed_ms']} ms"
        )
        for f in report["failures"]:
            inputs_str = ", ".join(f"{k}={v}" for k, v in (f.get("inputs") or {}).items())
            print(f"  [FAIL] {f['file']}:{f['function']}({inputs_str}) -> {f['exception']}: {f['message']}")
    return 0 if report["passed"] else 1


def _cmd_history(args: argparse.Namespace) -> int:
    import json
    from .history import list_reports

    from .security import minimize
    rows = minimize(list_reports(limit=args.limit))
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    if not rows:
        print("No saved reports under ~/.rattel/results yet.")
        return 0
    for row in rows:
        status = row.get("quality_gate") or "LEGACY_UNVERIFIED"
        print(f"  {row['id']} | {status} | Tests: {row.get('test_status')} | Contract: {row.get('contract_status')} | Fuzz: {row.get('fuzz_status')} | PBT: {row.get('pbt_status')} | Evidence: {row.get('evidence_state')} | Z3: {row.get('proof_status')} | {row['project']} | files={row['source_files']} | viol={row['total_violations']}")
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    server = create_server(host=args.host, port=args.port, workspace_root=Path(args.workspace).resolve())
    print(f"rattel_be API server listening on http://{args.host}:{args.port} (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping rattel_be server.")
    finally:
        server.server_close()
    return 0


def _verify_v3(args):
    import json
    from .alpha.core import run

    try:
        replay = None
        if args.replay:
            from .security import workspace_file
            path = Path(args.replay).absolute()
            replay_root = Path(path.anchor)
            with workspace_file(replay_root, path.relative_to(replay_root).as_posix()).open("rb") as evidence:
                raw = evidence.read(64001)
            if len(raw) > 64000:
                raise ValueError("Replay evidence exceeds limit")
            replay = json.loads(raw.decode("utf-8-sig"))
        result = run(Path(args.folder), args.registry, profile=args.profile, seed=args.seed,
                     require_job=args.require_job, replay=replay, requested_privacy=args.privacy_mode)
    except (OSError, ValueError, TypeError, RecursionError):
        print("Invalid registry or verification inputs", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    print(json.dumps(result, ensure_ascii=True, indent=2))
    if replay is not None:
        return 0 if any(row["replay"]["status"] == "MATCH" for row in result["rows"]) else 2
    return {"PASS": 0, "FAIL": 1}.get(result["gate"], 2)


def main(argv: list[str] | None = None) -> int:
    _configure_utf8()
    parser = argparse.ArgumentParser(prog="rattel-verify", description="Rattle-style Python contract verifier & API server.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_v3 = sub.add_parser("verify-v3", help="Run Alpha 1 obligations; JSON evidence v2")
    p_v3.add_argument("folder")
    p_v3.add_argument("--registry", required=True)
    p_v3.add_argument("--profile", choices=["STANDARD", "DEEP"], default="STANDARD")
    p_v3.add_argument("--seed", type=int, default=42)
    p_v3.add_argument("--require-job", action="store_true")
    p_v3.add_argument("--privacy-mode", choices=("LOCAL_PRIVATE", "SYNTHETIC_TEST", "AI_ASSISTED"))
    p_v3.add_argument("--replay", help="Path to one saved business evidence row")
    p_v3.set_defaults(func=_verify_v3)

    p_check = sub.add_parser("check", help="Kiểm tra hợp đồng @contract bằng phân tích tĩnh AST.")
    p_check.add_argument("paths", nargs="*", help="File hoặc thư mục .py cần kiểm tra.")
    p_check.set_defaults(func=_cmd_check)

    p_inspect = sub.add_parser("inspect", help="Quét dự án đa ngôn ngữ (Node/Go/Rust/Python/.NET), che secret và chạy test.")
    p_inspect.add_argument("folder", nargs="?", default=".")
    p_inspect.add_argument("--no-tests", action="store_true")
    p_inspect.add_argument("--fuzz", action=argparse.BooleanOptionalAction, default=None, help="Tự sinh case biên/ngẫu nhiên 0-token cho hàm Python thuần.")
    p_inspect.add_argument("--fuzz-cases", type=int, default=25)
    p_inspect.add_argument("--fuzz-seed", type=int, default=42)
    p_inspect.add_argument("--no-history", action="store_true")
    p_inspect.add_argument("--profile", choices=["QUICK","STANDARD","DEEP","CUSTOM"], default="STANDARD")
    p_inspect.add_argument("--budget", help="JSON budget for CUSTOM")
    p_inspect.add_argument("--trusted-replay", action="store_true", help="Replay witnesses from trusted function bodies")
    p_inspect.add_argument("--json", action="store_true")
    p_inspect.set_defaults(func=_cmd_inspect)

    p_fuzz = sub.add_parser("fuzz", help="Tự sinh case biên & ngẫu nhiên 0-token để tìm crash/vi phạm @contract.")
    p_fuzz.add_argument("folder", nargs="?", default=".")
    p_fuzz.add_argument("--cases", type=int, default=25, help="Số case tự sinh mỗi hàm (mặc định 25).")
    p_fuzz.add_argument("--seed", type=int, default=42, help="Seed cố định để tái lập kết quả.")
    p_fuzz.add_argument("--json", action="store_true")
    p_fuzz.set_defaults(func=_cmd_fuzz)

    p_hist = sub.add_parser("history", help="Xem lịch sử các lần chạy đã lưu trong ~/.rattel/results.")
    p_hist.add_argument("--limit", type=int, default=20)
    p_hist.add_argument("--json", action="store_true")
    p_hist.set_defaults(func=_cmd_history)

    p_demo = sub.add_parser("demo", help="Chạy minh họa kiểm chứng runtime + AST.")
    p_demo.set_defaults(func=_cmd_demo)

    p_serve = sub.add_parser("serve", help="Khởi động HTTP JSON API server cho rattel_fe.")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8765)
    p_serve.add_argument("--workspace", default=".")
    p_serve.set_defaults(func=_cmd_serve)

    args = parser.parse_args(argv)
    return int(args.func(args))
