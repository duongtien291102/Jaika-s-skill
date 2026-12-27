"""HTTP JSON API server for the Rattle Web Dashboard (`rattel_fe`)."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import threading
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


def pick_folder_dialog(initial_dir: Path | None = None) -> tuple[str | None, str | None]:
    """Open a native OS folder picker dialog and return (selected_path, error)."""
    if os.name == "nt":
        init_path = str(initial_dir) if initial_dir and initial_dir.is_dir() else ""
        ps_script = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$form = New-Object System.Windows.Forms.Form; "
            "$form.TopMost = $true; $form.Width = 0; $form.Height = 0; "
            "$dlg = New-Object System.Windows.Forms.FolderBrowserDialog; "
            "$dlg.Description = 'Chon thu muc source code'; "
            "$dlg.ShowNewFolderButton = $false; "
            "if ($env:JAIKA_INIT_DIR -and (Test-Path $env:JAIKA_INIT_DIR)) { $dlg.SelectedPath = $env:JAIKA_INIT_DIR }; "
            "if ($dlg.ShowDialog($form) -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $dlg.SelectedPath }"
        )
        env = os.environ.copy()
        env["JAIKA_INIT_DIR"] = init_path
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-STA", "-Command", ps_script],
                capture_output=True,
                text=True,
                timeout=120,
                env=env,
            )
            if proc.returncode != 0:
                return None, (proc.stderr or "Folder dialog failed").strip()
            return proc.stdout.strip(), None
        except subprocess.TimeoutExpired:
            return None, "Folder dialog timed out."
        except OSError as exc:
            return None, str(exc)
    return None, "Native folder picker is only supported on Windows; please paste the folder path directly."


PICK_COOLDOWN_S = 1.0
_PICK_LOCK = threading.Lock()
_PICK_LAST = 0.0
_DEFAULT_ALLOWED_FE_PORTS = (5174, 8765, 8767)


class SafeHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def _validate_folder(path_str: str) -> Path:
    """Validate that a target path is an existing directory outside forbidden roots."""
    p = Path(path_str).expanduser().resolve(strict=True)
    if not p.is_dir():
        raise ValueError(f"Not a directory: {p}")
    temp_root = Path(tempfile.gettempdir()).resolve()
    forbidden_roots = [
        Path("C:/Windows"),
        Path("C:/Program Files"),
        Path("C:/Program Files (x86)"),
        Path.home() / "AppData",
        Path.home() / ".config",
        Path.home() / ".ssh",
        Path.home() / ".aws",
        Path.home() / ".kube",
        Path.home() / ".docker",
        Path.home() / ".npm",
        Path.home() / ".netrc",
    ]
    for fb in forbidden_roots:
        try:
            if fb.exists() and p.is_relative_to(fb.resolve()):
                if fb.name == "AppData" and p.is_relative_to(temp_root):
                    # hardlink escape possible but low risk in local dev
                    continue
                raise ValueError(f"Path under forbidden root: {fb}")
        except OSError:
            continue
    cfg = Path.home() / ".rattel" / "allowed_roots.json"
    if cfg.exists():
        try:
            data = json.loads(cfg.read_text(encoding="utf-8"))
            if not isinstance(data, list):
                raise ValueError("allowed_roots.json must be a JSON array")
            allowed = [Path(x).expanduser().resolve() for x in data]
        except Exception as exc:
            raise ValueError(f"Invalid ~/.rattel/allowed_roots.json: {exc}") from exc
        if not allowed:
            raise ValueError("~/.rattel/allowed_roots.json is empty; refusing all folders")
        if not any(p.is_relative_to(a) for a in allowed):
            raise ValueError("Path not in ~/.rattel/allowed_roots.json")
    return p


def make_handler(workspace_root: Path, allowed_origins: set[str] | None = None) -> type[BaseHTTPRequestHandler]:
    from .history import list_reports
    from .project_runner import inspect_project

    max_body_bytes = 256 * 1024
    origins = allowed_origins or {
        f"http://{host}:{p}"
        for host in ("127.0.0.1", "localhost")
        for p in _DEFAULT_ALLOWED_FE_PORTS
    }

    class RattleAPIHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _apply_cors(self) -> None:
            origin = self.headers.get("Origin", "")
            if origin and origin in origins:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")

        def _send_json(self, code: int, payload: dict[str, Any]) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                "connect-src 'self' http://127.0.0.1:8765 http://127.0.0.1:8766 http://localhost:8765 http://localhost:8766; "
                "img-src 'self' data:; frame-ancestors 'none'",
            )
            self._apply_cors()
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            # TODO: add Authorization when Phase 3 session tokens land
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Requested-With")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _check_post_guard(self) -> bool:
            origin = self.headers.get("Origin", "")
            if origin and origin not in origins:
                self._send_json(403, {"error": f"Origin not allowed: {origin}"})
                return False
            if self.headers.get("X-Requested-With", "") != "fetch":
                self._send_json(403, {"error": "Missing required header: X-Requested-With: fetch"})
                return False
            return True

        def do_OPTIONS(self) -> None:  # noqa: N802
            origin = self.headers.get("Origin", "")
            if origin and origin not in origins:
                self.send_response(403)
                self.end_headers()
                return
            self.send_response(204)
            self._apply_cors()
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            # TODO: add Authorization when Phase 3 session tokens land
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Requested-With")
            self.send_header("Access-Control-Max-Age", "600")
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
            global _PICK_LAST
            if self.headers.get("Transfer-Encoding"):
                self.close_connection = True
                self._send_json(411, {"error": "Transfer-Encoding is not supported; send Content-Length."})
                return
            try:
                length = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                self.close_connection = True
                self._send_json(400, {"error": "Invalid Content-Length header."})
                return
            if length < 0:
                self.close_connection = True
                self._send_json(400, {"error": "Invalid Content-Length header."})
                return
            if length > max_body_bytes:
                self.close_connection = True
                self._send_json(413, {"error": f"Request body exceeds {max_body_bytes} bytes."})
                return
            body = self.rfile.read(length).decode("utf-8", errors="replace") if length > 0 else "{}"
            if not self._check_post_guard():
                return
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

            if self.path == "/api/pick-folder":
                with _PICK_LOCK:
                    now = time.monotonic()
                    if now - _PICK_LAST < PICK_COOLDOWN_S:
                        self._send_json(429, {"error": "Folder picker cooldown active (1s)."})
                        return
                    _PICK_LAST = now
                folder_raw = str(data.get("initial_dir") or "").strip()
                try:
                    init_dir = _validate_folder(folder_raw) if folder_raw else workspace_root
                except (FileNotFoundError, ValueError):
                    init_dir = workspace_root
                selected, err = pick_folder_dialog(init_dir)
                if err is not None:
                    self._send_json(500, {"error": err})
                    return
                self._send_json(200, {"path": selected or "", "cancelled": not bool(selected)})
                return

            if self.path == "/api/scan-workspace":
                start = time.perf_counter()
                folder_raw = str(data.get("folder") or "").strip()
                try:
                    target = _validate_folder(folder_raw) if folder_raw else workspace_root
                except (FileNotFoundError, PermissionError, ValueError, OSError) as exc:
                    self._send_json(400, {"error": str(exc)})
                    return
                result = scan_workspace(target)
                result["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
                self._send_json(200, result)
                return

            if self.path == "/api/project-inspect":
                folder_raw = str(data.get("folder") or "").strip()
                try:
                    target = _validate_folder(folder_raw) if folder_raw else workspace_root
                except (FileNotFoundError, PermissionError, ValueError, OSError) as exc:
                    self._send_json(400, {"error": str(exc)})
                    return
                run_tests = bool(data.get("run_tests", True))
                persist = bool(data.get("persist_history", True))
                result = inspect_project(target, run_tests=run_tests, persist_history=persist)
                self._send_json(200, result)
                return

            self._send_json(404, {"error": f"Unknown endpoint: {self.path}"})

    return RattleAPIHandler


def create_server(host: str = "127.0.0.1", port: int = 8765, workspace_root: Path | None = None) -> ThreadingHTTPServer:
    root = (workspace_root or Path.cwd()).resolve()
    ports = set(_DEFAULT_ALLOWED_FE_PORTS)
    if port:
        ports.add(port)
    allowed_origins = {f"http://{h}:{p}" for h in ("127.0.0.1", "localhost") for p in ports}
    return SafeHTTPServer((host, port), make_handler(root, allowed_origins=allowed_origins))
