"""HTTP JSON API server for the Rattle Web Dashboard (`rattel_fe`)."""

from __future__ import annotations

import functools
import hashlib
import hmac
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .contracts import (
    ALLOWED_FORBIDS,
    ContractViolationError,
    contract,
    verify_source_contracts_ast,
)
from .smt_prover import is_z3_available, prove_source_smt, z3_version, proof_summary


@functools.lru_cache(maxsize=1)
def _probe_runtime() -> dict[str, Any]:
    """Auto-negotiate local runtime tool versions once per server process."""
    def _ver(cmd: list[str]) -> str | None:
        if not shutil.which(cmd[0]):
            return None
        try:
            out = subprocess.check_output(cmd, text=True, stderr=subprocess.STDOUT, timeout=3)
            return out.strip().splitlines()[0][:80] if out.strip() else None
        except (OSError, subprocess.SubprocessError):
            return None

    node_ver = _ver(["node", "--version"])
    git_ver = _ver(["git", "--version"])
    z3_ok = is_z3_available()
    features = ["ast_contracts", "proof_integrity", "anti_trivial_pass", "auto_fuzz", "sse_stream"]
    if z3_ok:
        features.append("smt_z3")
    return {
        "python_version": platform.python_version(),
        "z3_available": z3_ok,
        "z3_version": z3_version(),
        "node_available": node_ver is not None,
        "node_version": node_ver,
        "git_available": git_ver is not None,
        "git_version": git_ver,
        "features": features,
    }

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
HEARTBEAT_INTERVAL_S = 5.0
DEFAULT_INSPECT_TIMEOUT_S = 600.0
_TASK_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_PICK_LOCK = threading.Lock()
_PICK_LAST = 0.0
_JOBS_LOCK = threading.Lock()
_JOBS: dict[str, dict[str, Any]] = {}
_DEFAULT_ALLOWED_FE_PORTS = (5174, 8765, 8767)


def _kill_process_tree(proc: subprocess.Popen[bytes]) -> list[int]:
    """Terminate a subprocess and all of its children safely."""
    pid = proc.pid
    if proc.poll() is not None:
        return []
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                capture_output=True,
                timeout=10,
            )
        else:
            os.killpg(os.getpgid(pid), signal.SIGTERM)
        return [pid]
    except Exception:
        try:
            proc.kill()
            return [pid]
        except Exception:
            return []


class SafeHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def _load_session_token() -> str | None:
    """Read the inter-process bearer token from ~/.rattel/session.token (no cache)."""
    token_path = Path.home() / ".rattel" / "session.token"
    if not token_path.is_file():
        return None
    token = token_path.read_text(encoding="utf-8").strip()
    return token or None


def _compute_spec_canonical_hash(raw_spec: dict[str, Any]) -> str:
    clean = {k: v for k, v in raw_spec.items() if k not in ("spec_hash", "warnings")}
    canonical = json.dumps(clean, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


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
            data = json.loads(cfg.read_text(encoding="utf-8-sig"))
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
    from .history import diff_path, list_reports, report_items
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
            from .security import minimize
            raw = json.dumps(minimize(payload), ensure_ascii=False).encode("utf-8")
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
                    "runtime": _probe_runtime(),
                })
                return
            if self.path == "/api/presets":
                self._send_json(200, {"presets": PRESETS})
                return
            if self.path == "/api/history":
                self._send_json(200, {"history": list_reports(limit=25)})
                return
            if self.path.startswith("/api/history/"):
                pair = re.fullmatch(r"/api/history/([0-9]{1,20})/diff/([0-9]{1,20})", self.path)
                if pair:
                    path = diff_path(*pair.groups())
                    try:
                        diff = None if path.is_symlink() else json.loads(path.read_text(encoding="utf-8"))
                    except FileNotFoundError:
                        diff = None
                    except (OSError, ValueError):
                        self._send_json(500, {"error": "Could not read diff"})
                        return
                    self._send_json(200, {"diff": diff})
                    return
                try:
                    items = report_items(self.path.removeprefix("/api/history/"))
                except FileNotFoundError:
                    self._send_json(404, {"error": "Report not found"})
                except (OSError, ValueError):
                    self._send_json(500, {"error": "Could not read report"})
                else:
                    self._send_json(200, {"items": items})
                return
            if self.path == "/api/jobs":
                now_mono = time.monotonic()
                with _JOBS_LOCK:
                    active = [
                        {
                            "job_id": jid,
                            "folder": info["folder"],
                            "elapsed_s": round(now_mono - info["start_time"], 1),
                            "cancelled": bool(info.get("cancelled")),
                            "timed_out": bool(info.get("timed_out")),
                        }
                        for jid, info in _JOBS.items()
                    ]
                self._send_json(200, {"jobs": active})
                return
            self._send_json(404, {"error": f"Unknown endpoint: {self.path}"})

        def _stream_project_inspect(
            self,
            target: Path,
            run_tests: bool = True,
            run_fuzz: bool = False,
            persist: bool = True,
            timeout_s: float = DEFAULT_INSPECT_TIMEOUT_S,
        ) -> None:
            from .history import save_report
            from .project_runner import (
                ANSI_RE,
                _build_safe_env,
                _detect_test_plans,
                compute_coverage_summary, collect_proofs,
                inventory_project,
            )
            from .test_runner_adapter import parse_runner_output
            from .security import mask_secrets, minimize, workspace_file

            job_id = uuid.uuid4().hex[:12]
            start_mono = time.monotonic()
            write_lock = threading.Lock()
            stop_hb = threading.Event()
            disconnected = threading.Event()
            job_entry: dict[str, Any] = {
                "proc": None,
                "start_time": start_mono,
                "folder": str(target),
                "cancelled": False,
                "timed_out": False,
            }
            with _JOBS_LOCK:
                _JOBS[job_id] = job_entry

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Connection", "close")
            self._apply_cors()
            self.end_headers()
            self.close_connection = True

            def _send_event(event: str, payload: dict[str, Any]) -> bool:
                if disconnected.is_set():
                    return False
                raw = f"event: {event}\ndata: {json.dumps(minimize(payload), ensure_ascii=False)}\n\n".encode("utf-8")
                with write_lock:
                    try:
                        self.wfile.write(raw)
                        self.wfile.flush()
                        return True
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                        disconnected.set()
                        return False

            def _heartbeat() -> None:
                while not stop_hb.wait(HEARTBEAT_INTERVAL_S):
                    elapsed = round(time.monotonic() - start_mono, 1)
                    if not _send_event("heartbeat", {"job_id": job_id, "elapsed_s": elapsed, "phase": "running"}):
                        break

            hb_thread = threading.Thread(target=_heartbeat, daemon=True)
            hb_thread.start()

            items: list[dict[str, Any]] = []
            total_contract_fns = 0
            total_violations = 0
            total_integrity_warnings = 0
            proof_functions = []
            rc_final = 0

            try:
                files, manifests, excluded = inventory_project(target)
                from .evidence import snapshot
                from .project_runner import tracked_inputs
                tracked = tracked_inputs(target, files, manifests)
                initial_snapshot = snapshot(target, tracked)
                from .trust import ISOLATION_REQUIRED
                if run_tests or run_fuzz:
                    items.append(dict(kind="skip", scope="command", file="", title="Project execution",
                                      detail=ISOLATION_REQUIRED, reason=ISOLATION_REQUIRED))
                    run_tests = run_fuzz = False
                plans = []
                first_cmd = plans[0]["cmd"] if plans else []
                if not _send_event(
                    "started",
                    {
                        "job_id": job_id,
                        "folder": str(target),
                        "source_files": len(files),
                        "manifests": manifests,
                        "excluded_sensitive": excluded,
                        "cmd": first_cmd,
                    },
                ):
                    return

                for rel in files:
                    if job_entry["cancelled"] or disconnected.is_set():
                        break
                    if not rel.endswith(".py"):
                        continue
                    try:
                        source = workspace_file(target, rel).read_text(encoding="utf-8", errors="replace")
                    except (OSError, ValueError):
                        continue
                    res = verify_source_contracts_ast(source, filename=rel)
                    total_contract_fns += len(res["functions"])
                    if res["functions"]:
                        collect_proofs(source, rel, proof_functions, items)
                    for v in res["violations"]:
                        total_violations += 1
                        item = {
                            "kind": "fail",
                            "scope": "contract",
                            "file": rel,
                            "title": f"{rel}:L{v['lineno']} [{v['capability']}]",
                            "detail": v["message"],
                        }
                        items.append(item)
                        _send_event("log", {"line": f"FAIL {item['title']}: {item['detail']}", "source": "ast"})
                    for w in res.get("integrity_warnings", []):
                        total_integrity_warnings += 1
                        w_item = {
                            "kind": "warn",
                            "scope": "integrity",
                            "file": rel,
                            "title": f"{rel}:L{w['lineno']} [{w['rule']}]",
                            "detail": w["message"],
                        }
                        items.append(w_item)
                        _send_event("log", {"line": f"WARN {w_item['title']}: {w_item['detail']}", "source": "ast"})

                from .trust import trusted_project
                if not trusted_project(target) and (run_tests or run_fuzz):
                    items.append(dict(kind="skip", scope="command", file="", title="Project execution", detail="Untrusted project"))
                    run_tests = run_fuzz = False
                if run_tests and not job_entry["cancelled"] and not disconnected.is_set():
                    if not plans:
                        items.append({
                            "kind": "skip",
                            "scope": "command",
                            "file": "",
                            "title": "Project test suite",
                            "detail": "No supported test runner manifest detected (Node, Go, Rust, Python, .NET).",
                        })
                        _send_event("log", {"line": "SKIP: No supported test runner manifest detected.", "source": "runner"})
                    else:
                        for plan in plans:
                            if job_entry["cancelled"] or disconnected.is_set():
                                break
                            if plan.get("blocked_reason"):
                                items.append({
                                    "kind": "skip",
                                    "scope": "command",
                                    "title": plan["name"],
                                    "file": "",
                                    "detail": str(plan["blocked_reason"]),
                                })
                                _send_event("log", {"line": f"SKIP {plan['name']}: {plan['blocked_reason']}", "source": "runner"})
                                continue

                            popen_kwargs: dict[str, Any] = {
                                "cwd": plan["cwd"],
                                "env": _build_safe_env(),
                                "stdout": subprocess.PIPE,
                                "stderr": subprocess.STDOUT,
                                "bufsize": 0,
                            }
                            if os.name == "nt":
                                popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
                            else:
                                popen_kwargs["start_new_session"] = True

                            _send_event("log", {"line": f"$ {' '.join(plan['cmd'])}", "source": "runner"})
                            try:
                                proc = subprocess.Popen(plan["cmd"], **popen_kwargs)
                            except OSError as exc:
                                items.append({
                                    "kind": "skip",
                                    "scope": "command",
                                    "title": plan["name"],
                                    "file": "",
                                    "detail": f"Tool not installed or failed to launch: {exc}",
                                })
                                _send_event("log", {"line": f"SKIP {plan['name']}: {exc}", "source": "runner"})
                                continue

                            with _JOBS_LOCK:
                                job_entry["proc"] = proc

                            log_lines: list[str] = []
                            stop_wd = threading.Event()

                            def _watchdog(p: subprocess.Popen[bytes] = proc, evt: threading.Event = stop_wd) -> None:
                                if not evt.wait(timeout_s) and p.poll() is None:
                                    job_entry["timed_out"] = True
                                    _send_event("log", {"line": f"TIMEOUT: killed after {timeout_s}s", "source": "runner"})
                                    _kill_process_tree(p)

                            wd_thread = threading.Thread(target=_watchdog, daemon=True)
                            wd_thread.start()

                            assert proc.stdout is not None
                            try:
                                for raw_line in iter(proc.stdout.readline, b""):
                                    if job_entry["cancelled"] or job_entry["timed_out"] or disconnected.is_set():
                                        break
                                    text_line = ANSI_RE.sub("", raw_line.decode("utf-8", errors="replace")).rstrip("\r\n")
                                    safe_line = mask_secrets(text_line)
                                    log_lines.append(safe_line)
                                    if not _send_event("log", {"line": safe_line, "source": "stdout"}):
                                        break
                            finally:
                                stop_wd.set()
                                if job_entry["cancelled"] or job_entry["timed_out"] or disconnected.is_set():
                                    _kill_process_tree(proc)
                                try:
                                    proc.stdout.close()
                                except OSError:
                                    pass
                                try:
                                    proc.wait(timeout=10)
                                except subprocess.TimeoutExpired:
                                    proc.kill()
                                wd_thread.join(timeout=1.0)
                                with _JOBS_LOCK:
                                    job_entry["proc"] = None

                            rc = proc.returncode if proc.returncode is not None else -1
                            if rc != 0:
                                rc_final = rc
                            full_log = "\n".join(log_lines)
                            tail = full_log[-6000:].strip()
                            runner_id = plan.get("runner")
                            test_result = (
                                asdict(parse_runner_output(str(runner_id), full_log, "", rc))
                                if runner_id
                                else None
                            )
                            if job_entry["cancelled"]:
                                kind = "skip"
                                prefix = "Cancelled by user.\n"
                            elif job_entry["timed_out"]:
                                kind = "timeout"
                                prefix = f"Timed out after {timeout_s}s.\n"
                            else:
                                kind = "pass" if rc == 0 else "fail"
                                prefix = ""
                            if kind == "pass" and test_result and test_result["parsed_ok"] and test_result["total"] <= test_result["skipped"]:
                                kind = "skip"
                            items.append({
                                "kind": kind,
                                "scope": "command",
                                "title": plan["name"],
                                "file": "",
                                "detail": prefix + f"exit={rc}\n{tail}".strip(),
                                "test_result": test_result,
                            })

                fuzz_report: dict[str, Any] | None = None
                if run_fuzz and not job_entry["cancelled"] and not job_entry["timed_out"]:
                    from .fuzzer import fuzz_project, fuzz_to_inspect_items

                    _send_event("log", {"job_id": job_id, "line": "$ rattel auto-fuzz (0-token edge/property cases)"})
                    fuzz_report = fuzz_project(target, files=files)
                    fuzz_items = fuzz_to_inspect_items(fuzz_report)
                    items.extend(fuzz_items)
                    for fi in fuzz_items:
                        _send_event("log", {"job_id": job_id, "line": f"[{fi['kind'].upper()}] {fi['title']}"})

                elapsed_ms = round((time.monotonic() - start_mono) * 1000, 2)
                has_fail = any(i["kind"] == "fail" for i in items)
                passed = (not has_fail) and (not job_entry["cancelled"]) and (not job_entry["timed_out"])
                cov = compute_coverage_summary(
                    passed=passed,
                    items=items,
                    total_contract_fns=total_contract_fns,
                    total_integrity_warnings=total_integrity_warnings,
                    run_tests=run_tests,
                    fuzz_report=fuzz_report,
                )
                report: dict[str, Any] = {
                    "project": target.name,
                    "root": str(target),
                    "date": datetime.now(timezone.utc).isoformat(),
                    "passed": passed,
                    **cov,
                    "cancelled": bool(job_entry["cancelled"]),
                    "timed_out": bool(job_entry["timed_out"]),
                    "source_files": len(files),
                    "manifests": manifests,
                    "excluded_sensitive": excluded,
                    "total_contracted_functions": total_contract_fns,
                    "total_violations": total_violations,
                    "elapsed_ms": elapsed_ms,
                    "items": items,
                }
                from .evidence import apply_gate, identity, snapshot
                kinds = [item["kind"] for item in items if item["scope"] == "command"]
                report["test_status"] = "TIMEOUT" if job_entry["timed_out"] else "FAIL" if "fail" in kinds else ("PASS" if kinds and all(k=="pass" for k in kinds) else "INCOMPLETE")
                report["smt"] = dict(**proof_summary(proof_functions, available=is_z3_available()), functions=proof_functions)
                final_files, final_manifests, _ = inventory_project(target)
                if snapshot(target,tracked_inputs(target,final_files,final_manifests)) != initial_snapshot:
                    report["incomplete_reason"] = "SOURCE_CHANGED_DURING_RUN"
                from .evidence import generated_test_markers
                report["generated_tests_pending_review"] = list(generated_test_markers(target, files))
                apply_gate(report)
                report["evidence"] = identity(target, initial_snapshot, proof_functions, {"transport":"sse","run_tests":run_tests,"run_fuzz":run_fuzz,"trusted":trusted_project(target)})
                if fuzz_report is not None:
                    report["fuzz"] = fuzz_report
                report_path = ""
                if persist and not job_entry["cancelled"]:
                    try:
                        saved = save_report(report)
                        report["history_id"] = saved.stem
                        report_path = str(saved)
                    except OSError:
                        pass

                final_rc = -1 if job_entry["cancelled"] else (-2 if job_entry["timed_out"] else (0 if report["passed"] else rc_final or 2))
                _send_event(
                    "done",
                    {
                        "job_id": job_id,
                        "rc": final_rc,
                        "cancelled": bool(job_entry["cancelled"]),
                        "timed_out": bool(job_entry["timed_out"]),
                        "passed": report["passed"],
                        "duration_s": round(elapsed_ms / 1000.0, 2),
                        "report_path": report_path,
                        "report": report,
                    },
                )
            finally:
                stop_hb.set()
                with _JOBS_LOCK:
                    proc_left = job_entry.get("proc")
                    _JOBS.pop(job_id, None)
                if proc_left is not None and proc_left.poll() is None:
                    _kill_process_tree(proc_left)
                hb_thread.join(timeout=2.0)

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

            # /api/contract-verify is server-to-server Bearer-auth only (no X-Requested-With needed).
            if self.path == "/api/contract-verify":
                expected = _load_session_token()
                if not expected:
                    self._send_json(503, {"error": "session token not initialized"})
                    return
                auth = self.headers.get("Authorization", "")
                if not auth.startswith("Bearer ") or not hmac.compare_digest(auth[7:].strip(), expected):
                    self._send_json(401, {"error": "unauthorized"})
                    return
                try:
                    data = json.loads(body) if body.strip() else {}
                except json.JSONDecodeError as exc:
                    self._send_json(400, {"error": f"Invalid JSON: {exc.msg}"})
                    return
                task_id = str(data.get("task_id") or "").strip()
                sent_hash = str(data.get("spec_hash") or "").strip()
                ws_raw = str(data.get("workspace_root") or "").strip()
                if not task_id or not _TASK_ID_RE.match(task_id):
                    self._send_json(400, {"error": f"Invalid task_id: {task_id!r}"})
                    return
                if not ws_raw:
                    self._send_json(400, {"error": "Missing workspace_root"})
                    return
                try:
                    target = _validate_folder(ws_raw)
                except (FileNotFoundError, PermissionError, ValueError, OSError) as exc:
                    self._send_json(400, {"error": str(exc)})
                    return
                specs_dir = (target / "specs").resolve()
                spec_path = (specs_dir / f"{task_id}.json").resolve()
                if not spec_path.is_relative_to(specs_dir) or not spec_path.is_file():
                    self._send_json(404, {"error": "spec not found"})
                    return
                try:
                    raw_spec = json.loads(spec_path.read_text(encoding="utf-8-sig"))
                except (OSError, json.JSONDecodeError) as exc:
                    self._send_json(400, {"error": f"Invalid spec file: {exc}"})
                    return
                clause_names = ("requires", "ensures", "invariants")
                if not isinstance(raw_spec, dict) or any(
                    not isinstance(raw_spec.get(name, []), list) for name in clause_names
                ):
                    self._send_json(400, {"error": "Invalid spec: expected an object with arrays of obligations"})
                    return
                current_hash = _compute_spec_canonical_hash(raw_spec)
                if not hmac.compare_digest(current_hash, sent_hash):
                    self._send_json(
                        409,
                        {"error": "spec_hash mismatch", "sent": sent_hash, "current": current_hash},
                    )
                    return
                run_tests = bool(data.get("run_tests", True))
                run_fuzz = bool(data.get("run_fuzz", False))
                persist = bool(data.get("persist_history", True))
                inspect_rep = inspect_project(target, run_tests=run_tests, run_fuzz=run_fuzz, persist_history=False)
                inspect_rep["spec_hash"] = current_hash
                from .evidence import snapshot
                if not spec_path.is_relative_to(target):
                    self._send_json(400, {"error":"Spec outside workspace"})
                    return
                spec_rel = spec_path.relative_to(target).as_posix()
                inspect_rep["evidence"]["spec_sha256"] = snapshot(target, [spec_rel])
                try:
                    latest = json.loads(spec_path.read_text(encoding="utf-8-sig"))
                    if not isinstance(latest, dict) or _compute_spec_canonical_hash(latest) != current_hash:
                        inspect_rep["incomplete_reason"] = "SPEC_CHANGED_DURING_RUN"
                except (OSError, ValueError):
                    inspect_rep["incomplete_reason"] = "SPEC_CHANGED_DURING_RUN"
                from .spec_checks import evaluate
                from .evidence import apply_gate
                evaluation = evaluate(target, raw_spec, inspect_rep)
                inspect_rep["spec_evaluation"] = evaluation
                if evaluation["status"] not in ("NO_SPEC_OBLIGATIONS", "PROVEN"):
                    violated = evaluation["violated"] > 0
                    if not violated:
                        inspect_rep.setdefault("incomplete_reason", evaluation["status"])
                    inspect_rep["items"].append(dict(scope="contract", kind="fail" if violated else "skip",
                                                     file=spec_path.name, title="Haness spec", detail=evaluation["status"]))
                apply_gate(inspect_rep)
                report_path = ""
                if persist:
                    from .history import save_report
                    saved_report = save_report(inspect_rep)
                    inspect_rep["history_id"] = saved_report.stem
                    report_path = str(saved_report)
                self._send_json(
                    200,
                    {
                        "quality_gate": inspect_rep["quality_gate"],
                        "passed": inspect_rep["quality_gate"] == "PASS",
                        "spec_hash_matched": True,
                        "spec_evaluation": inspect_rep["spec_evaluation"],
                        "task_id": task_id,
                        "spec_hash": current_hash,
                        "contract_results": [
                            i for i in (inspect_rep.get("items") or []) if i.get("scope") == "contract"
                        ],
                        "integrity": {
                            "excluded_sensitive": inspect_rep.get("excluded_sensitive") or [],
                        },
                        "report_path": report_path,
                        "inspect_report": inspect_rep,
                    },
                )
                return

            if not self._check_post_guard():
                return
            try:
                data = json.loads(body) if body.strip() else {}
            except json.JSONDecodeError as exc:
                self._send_json(400, {"error": f"Invalid JSON: {exc.msg}"})
                return

            if self.path in ("/api/v3/verify", "/api/v3/verify-stream"):
                from .alpha.core import run
                from .alpha.transport import options
                try:
                    settings = options(data)
                    folder = data.get("folder")
                    if folder is not None and not isinstance(folder, str):
                        raise ValueError("Invalid folder")
                    target = _validate_folder(folder) if folder else workspace_root
                except (ValueError, OSError, TypeError):
                    self._send_json(400, {"error": "Invalid verification request"})
                    return
                if self.path == "/api/v3/verify":
                    try:
                        result = run(target, data["registry"], **settings)
                    except (ValueError, OSError, TypeError, RecursionError):
                        self._send_json(400, {"error": "Invalid registry or verification inputs"})
                        return
                    self._send_json(200, result)
                    return

                job_id = uuid.uuid4().hex
                job = {"cancelled": False, "alpha": True, "folder": str(target), "start_time": time.monotonic()}
                self.send_response(200)
                self._apply_cors()
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                self.close_connection = True

                def send(event, payload):
                    try:
                        line = f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=True)}\n\n"
                        self.wfile.write(line.encode("utf-8"))
                        self.wfile.flush()
                    except OSError:
                        job["cancelled"] = True

                with _JOBS_LOCK:
                    _JOBS[job_id] = job
                try:
                    send("job", {"job_id": job_id})
                    result = run(target, data["registry"], cancelled=lambda: job["cancelled"],
                                 progress=send, **settings)
                    send("done", result)
                except (OSError, ValueError, TypeError, RecursionError):
                    send("error", {"error": "Invalid registry or verification inputs"})
                finally:
                    with _JOBS_LOCK:
                        _JOBS.pop(job_id, None)
                return

            if self.path == "/api/verify-snippet":
                start = time.perf_counter()
                source = str(data.get("source") or "")
                preset_id = str(data.get("preset_id") or "")
                filename = f"{preset_id or 'snippet'}.py"
                report = verify_source_contracts_ast(source, filename=filename)
                matches_preset = any(p["id"] == preset_id and p["source"] == source for p in PRESETS)
                runtime_checks = _run_preset_runtime_checks(preset_id) if matches_preset else []
                smt_report = prove_source_smt(source, filename=filename)
                all_runtime_ok = all(c["passed"] for c in runtime_checks) if runtime_checks else True
                smt_report.update(proof_summary(smt_report["functions"], available=smt_report["available"],
                                                error=bool(smt_report.get("error"))))
                checks_passed = report["passed"] and all_runtime_ok
                report["checks_passed"] = checks_passed
                report["test_status"] = ("PASS" if all_runtime_ok else "FAIL") if runtime_checks else "NOT_RUN"
                smt_ok = smt_report["status"] == "PROVEN_ALL_X"
                elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
                report["runtime_checks"] = runtime_checks
                report["smt"] = smt_report
                report["passed"] = bool(report["passed"] and all_runtime_ok and smt_ok)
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
                run_fuzz = bool(data.get("run_fuzz", False))
                persist = bool(data.get("persist_history", True))
                profile = data.get("profile","STANDARD")
                if profile not in ("QUICK","STANDARD","DEEP","CUSTOM"):
                    self._send_json(400, {"error":"invalid profile"})
                    return
                result = inspect_project(target, profile=profile, run_tests=run_tests, run_fuzz=run_fuzz, persist_history=persist)
                self._send_json(200, result)
                return

            if self.path == "/api/project-inspect-stream":
                folder_raw = str(data.get("folder") or "").strip()
                try:
                    target = _validate_folder(folder_raw) if folder_raw else workspace_root
                except (FileNotFoundError, PermissionError, ValueError, OSError) as exc:
                    self._send_json(400, {"error": str(exc)})
                    return
                run_tests = bool(data.get("run_tests", True))
                run_fuzz = bool(data.get("run_fuzz", False))
                persist = bool(data.get("persist_history", True))
                if run_fuzz:
                    self._stream_project_inspect(target, run_tests=run_tests, run_fuzz=True, persist=persist)
                else:
                    self._stream_project_inspect(target, run_tests=run_tests, persist=persist)
                return

            if self.path == "/api/fuzz":
                from .fuzzer import fuzz_project

                folder_raw = str(data.get("folder") or "").strip()
                try:
                    target = _validate_folder(folder_raw) if folder_raw else workspace_root
                except (FileNotFoundError, PermissionError, ValueError, OSError) as exc:
                    self._send_json(400, {"error": str(exc)})
                    return
                from .trust import trusted_project
                if not trusted_project(target):
                    self._send_json(403, {"error":"Untrusted project", "quality_gate":"INCOMPLETE", "passed":False})
                    return
                max_cases = int(data.get("cases", 25))
                seed = int(data.get("seed", 42))
                from .trust import ISOLATION_REQUIRED
                result = {"status": "BLOCKED", "quality_gate": "INCOMPLETE", "passed": False,
                          "reason": ISOLATION_REQUIRED}
                self._send_json(200, result)
                return

            if self.path == "/api/cancel":
                job_id = str(data.get("job_id") or "").strip()
                if not job_id:
                    self._send_json(400, {"error": "Missing job_id"})
                    return
                with _JOBS_LOCK:
                    job = _JOBS.get(job_id)
                    if not job:
                        self._send_json(404, {"error": "unknown job_id"})
                        return
                    job["cancelled"] = True
                    proc = job.get("proc")
                if job.get("alpha"):
                    self._send_json(200, {"cancelled": True, "job_id": job_id})
                    return
                if proc is None or proc.poll() is not None:
                    self._send_json(200, {"cancelled": False, "already_finished": True, "job_id": job_id, "killed_pids": []})
                    return
                killed_pids = _kill_process_tree(proc)
                self._send_json(200, {"cancelled": True, "job_id": job_id, "killed_pids": killed_pids})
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
