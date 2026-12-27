"""HTTP JSON API server for the Rattle Web Dashboard (`rattel_fe`)."""

from __future__ import annotations

import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .contracts import (
    ALLOWED_FORBIDS,
    ContractViolationError,
    contract,
    verify_source_contracts_ast,
)

PRESETS: list[dict[str, str]] = [
    {
        "id": "safe_wallet",
        "title": "Safe Wallet Ledger (PASS)",
        "description": "Hợp đồng bảo toàn số dư và chứng minh không gọi mạng, subprocess hay ghi file.",
        "source": '''from rattel_verify import contract

@contract(
    requires=[lambda balance, amount: balance >= 0 and amount > 0],
    ensures=[lambda result, balance, amount: result == balance + amount],
    forbids=("network", "subprocess", "filesystem_write", "eval"),
)
def deposit(balance: int, amount: int) -> int:
    return balance + amount

@contract(
    requires=[lambda sender, receiver, amount: sender >= amount and amount > 0 and receiver >= 0],
    ensures=[lambda result, sender, receiver: result[0] + result[1] == sender + receiver],
    forbids=("network", "subprocess", "filesystem_write", "eval"),
)
def transfer(sender: int, receiver: int, amount: int) -> tuple[int, int]:
    return sender - amount, receiver + amount
''',
    },
    {
        "id": "network_leak",
        "title": "Hidden Socket Leak (FAIL)",
        "description": "Hàm cam kết forbids=('network',) nhưng lén import socket và gửi dữ liệu ra ngoài.",
        "source": '''import socket
from rattel_verify import contract

@contract(
    requires=[lambda payload: len(payload) > 0],
    ensures=[lambda result: result is True],
    forbids=("network", "subprocess", "filesystem_write"),
)
def sanitize_local_only(payload: str) -> bool:
    sock = socket.socket()
    sock.connect(("example.com", 443))
    return True
''',
    },
    {
        "id": "broken_discount",
        "title": "Broken Fee Postcondition (RUNTIME FAIL)",
        "description": "AST sạch nhưng kiểm tra runtime phát hiện vi phạm postcondition khi giảm giá vượt 100%.",
        "source": '''from rattel_verify import contract

@contract(
    requires=[lambda price, percent: price >= 0 and percent >= 0],
    ensures=[lambda result, price: 0 <= result <= price],
    forbids=("network", "subprocess", "filesystem_write", "eval"),
)
def apply_discount(price: float, percent: float) -> float:
    # Bug: chưa chặn percent > 100 nên có thể trả về giá âm
    return price * (1.0 - percent / 100.0)
''',
    },
]


def _run_preset_runtime_checks(preset_id: str) -> list[dict[str, Any]]:
    """Run predefined trusted runtime tests ONLY (never executes untrusted user strings)."""
    checks: list[dict[str, Any]] = []
    if preset_id == "safe_wallet":
        @contract(
            requires=[lambda balance, amount: balance >= 0 and amount > 0],
            ensures=[lambda result, balance, amount: result == balance + amount],
            forbids=("network", "subprocess", "filesystem_write", "eval"),
        )
        def deposit(balance: int, amount: int) -> int:
            return balance + amount

        @contract(
            requires=[lambda sender, receiver, amount: sender >= amount and amount > 0 and receiver >= 0],
            ensures=[lambda result, sender, receiver: result[0] + result[1] == sender + receiver],
            forbids=("network", "subprocess", "filesystem_write", "eval"),
        )
        def transfer(sender: int, receiver: int, amount: int) -> tuple[int, int]:
            return sender - amount, receiver + amount

        checks.append({
            "case": "deposit(100, 25) == 125",
            "passed": deposit(100, 25) == 125,
            "detail": "Pre/postconditions and negative-space capability guards passed.",
        })
        try:
            transfer(50, 10, 99)
            checks.append({"case": "transfer(50, 10, 99) rejected", "passed": False, "detail": "Did not reject overdraft!"})
        except ContractViolationError as exc:
            checks.append({"case": "transfer(50, 10, 99) rejected", "passed": True, "detail": str(exc)})
    elif preset_id == "broken_discount":
        @contract(
            requires=[lambda price, percent: price >= 0 and percent >= 0],
            ensures=[lambda result, price: 0 <= result <= price],
            forbids=("network", "subprocess", "filesystem_write", "eval"),
        )
        def apply_discount(price: float, percent: float) -> float:
            return price * (1.0 - percent / 100.0)

        checks.append({
            "case": "apply_discount(100, 20) == 80",
            "passed": apply_discount(100, 20) == 80.0,
            "detail": "Valid nominal discount succeeded.",
        })
        try:
            apply_discount(100, 150)
            checks.append({"case": "apply_discount(100, 150) invariant", "passed": False, "detail": "Allowed negative price."})
        except ContractViolationError as exc:
            checks.append({"case": "apply_discount(100, 150) invariant", "passed": False, "detail": str(exc)})
    elif preset_id == "network_leak":
        checks.append({
            "case": "Static gate blocks execution",
            "passed": False,
            "detail": "Refused to execute function after AST prover detected forbidden 'network' usage.",
        })
    return checks


def scan_workspace(workspace_root: Path) -> dict[str, Any]:
    """Scan Python files in workspace_root for Rattle contracts and violations."""
    excluded = {".git", "__pycache__", ".venv", "venv", "build", "dist"}
    files_report: list[dict[str, Any]] = []
    total_violations = 0
    total_functions = 0
    for py_file in sorted(workspace_root.rglob("*.py")):
        if any(part in excluded for part in py_file.parts):
            continue
        source = py_file.read_text(encoding="utf-8", errors="replace")
        res = verify_source_contracts_ast(source, filename=py_file.relative_to(workspace_root).as_posix())
        if res["functions"] or not res["passed"]:
            files_report.append(res)
            total_functions += len(res["functions"])
            total_violations += len(res["violations"])
    return {
        "workspace": str(workspace_root),
        "scanned_contract_files": len(files_report),
        "total_contracted_functions": total_functions,
        "total_violations": total_violations,
        "passed": total_violations == 0,
        "files": files_report,
    }


def make_handler(workspace_root: Path) -> type[BaseHTTPRequestHandler]:
    from .history import list_reports
    from .project_runner import inspect_project

    max_body_bytes = 256 * 1024

    class RattleAPIHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_json(self, code: int, payload: dict[str, Any]) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_OPTIONS(self) -> None:  # noqa: N802
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/api/health":
                self._send_json(200, {
                    "status": "ok",
                    "service": "rattel_be",
                    "version": "0.2.0",
                    "capabilities": sorted(ALLOWED_FORBIDS),
                })
                return
            if self.path == "/api/presets":
                self._send_json(200, {"presets": PRESETS})
                return
            if self.path == "/api/history":
                self._send_json(200, {"history": list_reports(limit=25)})
                return
            self._send_json(404, {"error": f"Unknown endpoint: {self.path}"})

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length") or "0")
            if length > max_body_bytes:
                self._send_json(413, {"error": f"Request body exceeds {max_body_bytes} bytes."})
                return
            body = self.rfile.read(length).decode("utf-8", errors="replace") if length > 0 else "{}"
            try:
                data = json.loads(body) if body.strip() else {}
            except json.JSONDecodeError as exc:
                self._send_json(400, {"error": f"Invalid JSON: {exc.msg}"})
                return

            if self.path == "/api/verify-snippet":
                start = time.perf_counter()
                source = str(data.get("source") or "")
                preset_id = str(data.get("preset_id") or "")
                report = verify_source_contracts_ast(source, filename=f"{preset_id or 'snippet'}.py")
                runtime_checks = _run_preset_runtime_checks(preset_id) if preset_id else []
                all_runtime_ok = all(c["passed"] for c in runtime_checks) if runtime_checks else True
                elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
                report["runtime_checks"] = runtime_checks
                report["passed"] = bool(report["passed"] and all_runtime_ok)
                report["elapsed_ms"] = elapsed_ms
                self._send_json(200, report)
                return

            if self.path == "/api/scan-workspace":
                start = time.perf_counter()
                result = scan_workspace(workspace_root)
                result["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
                self._send_json(200, result)
                return

            if self.path == "/api/project-inspect":
                folder_raw = str(data.get("folder") or "").strip()
                target = Path(folder_raw).resolve() if folder_raw else workspace_root
                run_tests = bool(data.get("run_tests", True))
                persist = bool(data.get("persist_history", True))
                if not target.is_dir():
                    self._send_json(400, {"error": f"Directory not found: {target}"})
                    return
                result = inspect_project(target, run_tests=run_tests, persist_history=persist)
                self._send_json(200, result)
                return

            self._send_json(404, {"error": f"Unknown endpoint: {self.path}"})

    return RattleAPIHandler


def create_server(host: str = "127.0.0.1", port: int = 8765, workspace_root: Path | None = None) -> ThreadingHTTPServer:
    root = (workspace_root or Path.cwd()).resolve()
    return ThreadingHTTPServer((host, port), make_handler(root))
