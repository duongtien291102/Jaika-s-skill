"""HTTP JSON API server for the Carbon + Hydrogen Harness Web Dashboard (`haness_fe`)."""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .backends import DemoSimulationBackend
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
from .verifier import run_verification


def run_isolated_simulation(scenario: str = "normal_fix") -> dict[str, Any]:
    """Run an offline Carbon+Hydrogen simulation in a temporary directory."""
    mode = "carbon_escalation" if scenario == "carbon_escalation" else "normal_fix"
    with tempfile.TemporaryDirectory() as tmp:
        tmp_root = Path(tmp)
        (tmp_root / "tests").mkdir(parents=True, exist_ok=True)
        harness = DualModelHarness(tmp_root, DemoSimulationBackend(mode=mode))
        result = harness.run_task("Implement safe_discount with strict [0, 100] bounds.", run_tests=True, max_rounds=6)
        payload = result.to_dict()
        payload["scenario"] = mode
        return payload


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
_RUN_LOCK = threading.Lock()
_DEFAULT_ALLOWED_FE_PORTS = (5173, 8766)


def ensure_session_token(token_path: Path | None = None) -> str:
    """Create or reuse the inter-process bearer token atomically at ~/.rattel/session.token."""
    path = token_path or (Path.home() / ".rattel" / "session.token")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        existing = path.read_text(encoding="utf-8").strip()
        if len(existing) >= 32:
            return existing
    token = secrets.token_urlsafe(32)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(token, encoding="utf-8")
    # Note: POSIX chmod 0o600; on Windows user home ACL protects the file.
    if os.name != "nt":
        os.chmod(tmp, 0o600)
    tmp.replace(path)
    return token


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
    state: dict[str, Any] = {"latest_simulation": None, "workspace_root": workspace_root}
    max_body_bytes = 256 * 1024
    origins = allowed_origins or {
        f"http://{host}:{p}"
        for host in ("127.0.0.1", "localhost")
        for p in _DEFAULT_ALLOWED_FE_PORTS
    }

    class HarnessAPIHandler(BaseHTTPRequestHandler):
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
                self._send_json(200, {"status": "ok", "service": "haness_be", "version": "0.1.0"})
                return
            if self.path == "/api/state":
                current_root: Path = state["workspace_root"]
                policy = load_policy(current_root)
                scope = load_active_scope(current_root)
                self._send_json(200, {
                    "workspace": str(current_root),
                    "policy": policy.to_dict(),
                    "active_scope": scope.to_dict() if scope else None,
                    "latest_simulation": state["latest_simulation"],
                })
                return
            if self.path == "/api/specs":
                from .spec import SpecValidationError, load_spec

                current_root = state["workspace_root"]
                specs_dir = current_root / "specs"
                items: list[dict[str, Any]] = []
                if specs_dir.is_dir():
                    files = sorted(
                        (p for p in specs_dir.glob("*.json") if p.is_file() and not p.is_symlink()),
                        key=lambda p: p.stat().st_mtime,
                        reverse=True,
                    )
                    for sp in files:
                        try:
                            spec = load_spec(sp, current_root)
                            items.append({
                                "task_id": spec.task_id,
                                "created_at": spec.created_at,
                                "allowed_paths": list(spec.allowed_paths),
                                "test_files": list(spec.test_files),
                                "requires_count": len(spec.requires),
                                "ensures_count": len(spec.ensures),
                                "hash": spec.spec_hash,
                                "valid": True,
                            })
                        except SpecValidationError as exc:
                            items.append({
                                "task_id": sp.stem,
                                "valid": False,
                                "error": str(exc),
                            })
                self._send_json(200, {"specs": items, "workspace_root": str(current_root)})
                return
            if self.path.startswith("/api/specs/"):
                import re as _re
                from .spec import SpecValidationError, load_spec

                task_id = self.path[len("/api/specs/"):].strip()
                if not _re.match(r"^[A-Za-z0-9_-]+$", task_id):
                    self._send_json(400, {"error": f"Invalid task_id: {task_id!r}"})
                    return
                current_root = state["workspace_root"]
                specs_dir = (current_root / "specs").resolve()
                spec_path = (specs_dir / f"{task_id}.json").resolve()
                if not spec_path.is_relative_to(specs_dir) or not spec_path.is_file():
                    self._send_json(404, {"error": "spec not found"})
                    return
                try:
                    spec = load_spec(spec_path, current_root)
                except SpecValidationError as exc:
                    self._send_json(400, {"valid": False, "error": str(exc)})
                    return
                self._send_json(200, {"valid": True, "spec": spec.to_dict()})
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

            current_root: Path = state["workspace_root"]
            policy = load_policy(current_root)
            scope = load_active_scope(current_root)

            if self.path == "/api/pick-folder":
                with _PICK_LOCK:
                    now = time.monotonic()
                    if now - _PICK_LAST < PICK_COOLDOWN_S:
                        self._send_json(429, {"error": "Folder picker cooldown active (1s)."})
                        return
                    _PICK_LAST = now
                selected, err = pick_folder_dialog(current_root)
                if err is not None:
                    self._send_json(500, {"error": err})
                    return
                self._send_json(200, {"path": selected or "", "cancelled": not bool(selected)})
                return

            if self.path == "/api/workspace":
                raw_path = str(data.get("path") or "").strip()
                try:
                    target = _validate_folder(raw_path) if raw_path else workspace_root
                except (FileNotFoundError, PermissionError, ValueError, OSError) as exc:
                    self._send_json(400, {"error": str(exc)})
                    return
                state["workspace_root"] = target
                new_policy = load_policy(target)
                new_scope = load_active_scope(target)
                self._send_json(200, {
                    "workspace": str(target),
                    "policy": new_policy.to_dict(),
                    "active_scope": new_scope.to_dict() if new_scope else None,
                })
                return

            if self.path == "/api/guard-check":
                kind = str(data.get("kind") or "path_write")
                target = str(data.get("target") or "")
                if kind == "command":
                    decision, reason = check_command(target, current_root, policy)
                elif kind == "path_read":
                    decision, reason = check_path_access(target, current_root, policy, scope=scope, mode="read")
                else:
                    decision, reason = check_path_access(target, current_root, policy, scope=scope, mode="write")
                self._send_json(200, {"kind": kind, "target": target, "decision": decision, "reason": reason, "tokens_used": 0})
                return

            if self.path == "/api/spec/load":
                if not _RUN_LOCK.acquire(blocking=False):
                    self._send_json(409, {"error": "task currently running; cannot change spec"})
                    return
                try:
                    from .spec import SpecValidationError, load_spec

                    task_id = str(data.get("task_id") or "").strip()
                    spec_path_raw = str(data.get("spec_path") or "").strip()
                    if spec_path_raw:
                        spec_path = Path(spec_path_raw)
                    elif task_id:
                        spec_path = current_root / "specs" / f"{task_id}.json"
                    else:
                        self._send_json(400, {"error": "Provide task_id or spec_path."})
                        return
                    try:
                        spec = load_spec(spec_path, current_root)
                    except SpecValidationError as exc:
                        self._send_json(400, {"error": str(exc)})
                        return
                    locked_scope = ActiveScope.from_spec(spec)
                    save_active_scope(current_root, locked_scope)
                    state["active_spec"] = spec.to_dict()
                    self._send_json(200, {"active_scope": locked_scope.to_dict(), "spec": spec.to_dict()})
                    return
                finally:
                    _RUN_LOCK.release()

            if self.path == "/api/spec/unload":
                if not _RUN_LOCK.acquire(blocking=False):
                    self._send_json(409, {"error": "task currently running; cannot unload spec"})
                    return
                try:
                    if not data.get("confirm"):
                        self._send_json(400, {"error": "Missing confirm: true"})
                        return
                    clear_active_scope(current_root)
                    state["active_spec"] = None
                    self._send_json(200, {"active_scope": None, "spec": None})
                    return
                finally:
                    _RUN_LOCK.release()

            if self.path == "/api/scope":
                if scope is not None and scope.spec_locked:
                    self._send_json(
                        409,
                        {
                            "error": (
                                "spec loaded; allowed_paths is read-only. "
                                "Use POST /api/spec/load to switch task, or POST /api/spec/unload to exit spec mode."
                            )
                        },
                    )
                    return
                action = str(data.get("action") or "set")
                if action == "clear":
                    clear_active_scope(current_root)
                    self._send_json(200, {"active_scope": None})
                    return
                new_scope = ActiveScope(
                    task=str(data.get("task") or "Scoped task"),
                    allowed_paths=[str(p).strip() for p in (data.get("allowed_paths") or []) if str(p).strip()],
                    invariants=[str(i).strip() for i in (data.get("invariants") or []) if str(i).strip()],
                )
                save_active_scope(current_root, new_scope)
                self._send_json(200, {"active_scope": new_scope.to_dict(), "deprecated": True})
                return

            if self.path == "/api/verify":
                run_tests = bool(data.get("run_tests", True))
                folder_raw = str(data.get("folder") or "").strip()
                try:
                    target = _validate_folder(folder_raw) if folder_raw else current_root
                except (FileNotFoundError, PermissionError, ValueError, OSError) as exc:
                    self._send_json(400, {"error": str(exc)})
                    return
                report = run_verification(target, run_tests=run_tests)
                payload = report.to_dict()
                payload["workspace"] = str(target)
                self._send_json(200, payload)
                return

            if self.path == "/api/simulate":
                scenario = str(data.get("scenario") or "normal_fix")
                sim = run_isolated_simulation(scenario)
                state["latest_simulation"] = sim
                self._send_json(200, sim)
                return

            if self.path == "/api/run-task":
                # Note: blocking in Phase 3 (no cancel endpoint yet; restart server to cancel until Phase 3.5).
                if not _RUN_LOCK.acquire(blocking=False):
                    self._send_json(409, {"error": "another task running"})
                    return
                try:
                    from .integrity import compare_snapshots, take_snapshot
                    from .spec import SpecValidationError, load_spec

                    spec_id = str(data.get("spec_id") or "").strip()
                    prompt = str(data.get("prompt") or "").strip()
                    rattel_url = str(data.get("rattel_url") or "http://127.0.0.1:8765").strip().rstrip("/")
                    run_tests = bool(data.get("run_tests", True))
                    use_demo = bool(data.get("use_demo", not bool(os.environ.get("GEMINI_API_KEY"))))
                    timeout_s = min(3600, max(10, int(data.get("timeout_s") or 900)))
                    if not spec_id:
                        self._send_json(400, {"error": "Missing spec_id"})
                        return
                    if not prompt:
                        self._send_json(400, {"error": "Missing prompt"})
                        return

                    run_id = uuid.uuid4().hex[:12]
                    t0 = time.monotonic()
                    spec_path = current_root / "specs" / f"{spec_id}.json"
                    try:
                        spec = load_spec(spec_path, current_root)
                    except SpecValidationError as exc:
                        self._send_json(400, {"error": str(exc)})
                        return

                    keep_spec = bool(data.get("keep_spec", False))
                    locked_scope = ActiveScope.from_spec(spec)
                    save_active_scope(current_root, locked_scope)
                    state["active_spec"] = spec.to_dict()
                    try:
                        snapshot_before = take_snapshot(spec.workspace_root)
                        ledger: dict[str, Any]
                        harness_ok = True
                        harness_summary = ""
                        if use_demo:
                            sim_result = run_isolated_simulation(str(data.get("scenario") or "normal_fix"))
                            ledger = sim_result.get("ledger") or {}
                            harness_ok = bool(sim_result.get("success", True))
                            harness_summary = "demo_simulation"
                        else:
                            harness_ok = False
                            ledger = {"carbon_calls": 0, "hydrogen_calls": 0, "zero_token_local_checks": 0}
                            harness_summary = "live_llm_not_configured"

                        snapshot_after = take_snapshot(spec.workspace_root)
                        integrity = compare_snapshots(snapshot_before, snapshot_after, locked_scope)

                        quarantined: list[str] = []
                        if integrity.forbidden_files_touched:
                            for rel_path in integrity.forbidden_files_touched:
                                fpath = spec.workspace_root / rel_path
                                if fpath.is_file() and not fpath.is_symlink():
                                    qpath = fpath.with_name(fpath.name + ".ai-modified")
                                    try:
                                        fpath.rename(qpath)
                                        quarantined.append(rel_path)
                                    except OSError:
                                        pass

                        verify_report: dict[str, Any] | None = None
                        verify_error: str | None = None
                        if integrity.passed and data.get("call_rattel", True):
                            token = ensure_session_token()
                            req = urllib.request.Request(
                                f"{rattel_url}/api/contract-verify",
                                data=json.dumps(
                                    {
                                        "task_id": spec.task_id,
                                        "spec_hash": spec.spec_hash,
                                        "workspace_root": str(spec.workspace_root),
                                        "run_tests": run_tests,
                                        "persist_history": True,
                                    }
                                ).encode("utf-8"),
                                headers={
                                    "Content-Type": "application/json",
                                    "Authorization": f"Bearer {token}",
                                },
                                method="POST",
                            )
                            try:
                                with urllib.request.urlopen(req, timeout=min(timeout_s, 600)) as resp:
                                    verify_report = json.loads(resp.read().decode("utf-8"))
                            except urllib.error.HTTPError as exc:
                                err_body = exc.read().decode("utf-8", errors="replace")
                                verify_error = f"HTTP {exc.code}: {err_body}"
                            except (urllib.error.URLError, ConnectionRefusedError, TimeoutError, OSError) as exc:
                                verify_error = f"rattel_be unreachable: {exc}"

                        duration_s = round(time.monotonic() - t0, 2)
                        verify_ok = bool(verify_report.get("passed")) if verify_report is not None else (not data.get("call_rattel", True))
                        passed = bool(harness_ok and integrity.passed and verify_ok and not verify_error)

                        result_payload: dict[str, Any] = {
                            "run_id": run_id,
                            "task_id": spec.task_id,
                            "date": datetime.now(timezone.utc).isoformat(),
                            "passed": passed,
                            "spec_hash": spec.spec_hash,
                            "mode": harness_summary,
                            "integrity": integrity.to_dict(),
                            "quarantined": quarantined,
                            "verify_report": verify_report,
                            "verify_error": verify_error,
                            "ledger": ledger,
                            "duration_s": duration_s,
                        }
                        if integrity.forbidden_files_touched:
                            result_payload["severity"] = "critical"
                            result_payload["warning"] = "DO NOT COMMIT — forbidden files touched"

                        hist_dir = Path.home() / ".harness" / "results"
                        try:
                            hist_dir.mkdir(parents=True, exist_ok=True)
                            report_file = hist_dir / f"{run_id}.json"
                            report_file.write_text(
                                json.dumps(result_payload, ensure_ascii=False, indent=2),
                                encoding="utf-8",
                            )
                            result_payload["report_path"] = str(report_file)
                        except OSError:
                            pass

                        self._send_json(200, result_payload)
                        return
                    finally:
                        if not keep_spec:
                            clear_active_scope(current_root)
                            state["active_spec"] = None
                finally:
                    _RUN_LOCK.release()

            self._send_json(404, {"error": f"Unknown endpoint: {self.path}"})

    return HarnessAPIHandler


def create_server(host: str = "127.0.0.1", port: int = 8766, workspace_root: Path | None = None) -> ThreadingHTTPServer:
    root = (workspace_root or Path.cwd()).resolve()
    ensure_session_token()
    ports = set(_DEFAULT_ALLOWED_FE_PORTS)
    if port:
        ports.add(port)
    allowed_origins = {f"http://{h}:{p}" for h in ("127.0.0.1", "localhost") for p in ports}
    return SafeHTTPServer((host, port), make_handler(root, allowed_origins=allowed_origins))
