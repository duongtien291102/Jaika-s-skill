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
    excluded = {".git", "__pycache__", ".venv", "venv", "build", "dist"}
    collected: list[Path] = []
    targets = [Path(p) for p in paths] if paths else [Path.cwd()]
    for target in targets:
        if target.is_file() and target.suffix == ".py":
            collected.append(target)
        elif target.is_dir():
            for item in sorted(target.rglob("*.py")):
                if not any(part in excluded for part in item.parts):
                    collected.append(item)
    return collected


def _cmd_check(args: argparse.Namespace) -> int:
    files = _collect_py_files(args.paths)
    total_violations = 0
    for py_file in files:
        violations = verify_file_contracts_ast(py_file)
        if violations:
            total_violations += len(violations)
            print(f"FAIL {py_file}:")
            for v in violations:
                print(f"  L{v['lineno']} [{v['capability']}] {v['message']}")
    if total_violations:
        print(f"\nRattle AST Check FAILED: {total_violations} violation(s) across {len(files)} file(s).")
        return 1
    print(f"Rattle AST Check PASS: 0 violations across {len(files)} file(s).")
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


def main(argv: list[str] | None = None) -> int:
    _configure_utf8()
    parser = argparse.ArgumentParser(prog="rattel-verify", description="Rattle-style Python contract verifier & API server.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="Kiểm tra hợp đồng @contract bằng phân tích tĩnh AST.")
    p_check.add_argument("paths", nargs="*", help="File hoặc thư mục .py cần kiểm tra.")
    p_check.set_defaults(func=_cmd_check)

    p_demo = sub.add_parser("demo", help="Chạy minh họa kiểm chứng runtime + AST.")
    p_demo.set_defaults(func=_cmd_demo)

    p_serve = sub.add_parser("serve", help="Khởi động HTTP JSON API server cho rattel_fe.")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8765)
    p_serve.add_argument("--workspace", default=".")
    p_serve.set_defaults(func=_cmd_serve)

    args = parser.parse_args(argv)
    return int(args.func(args))
