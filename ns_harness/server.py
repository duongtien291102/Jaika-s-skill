"""HTTP JSON API server for the Carbon + Hydrogen Harness Web Dashboard (`haness_fe`)."""

from __future__ import annotations

import functools
import json
import os
import platform
import secrets
import shutil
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

from .policy import (
    ActiveScope,
    check_command,
    check_path_access,
    clear_active_scope,
    load_active_scope,
    load_policy,
    save_active_scope,
)
from .task_runner import ensure_session_token, list_workspace_specs, run_isolated_simulation, run_task
from .verifier import run_verification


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
    return {
        "python_version": platform.python_version(),
        "node_available": node_ver is not None,
        "node_version": node_ver,
        "git_available": git_ver is not None,
        "git_version": git_ver,
        "features": ["spec_lock", "integrity_check", "run_task", "demo_simulation"],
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
_RUN_LOCK = threading.Lock()
_DEFAULT_ALLOWED_FE_PORTS = (5173, 8766)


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
                self._send_json(200, {
                    "status": "ok",
                    "service": "haness_be",
                    "version": "0.1.0",
                    "runtime": _probe_runtime(),
                })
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
                current_root = state["workspace_root"]
                items = list_workspace_specs(current_root)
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
                    from .spec import SpecValidationError

                    spec_id = str(data.get("spec_id") or "").strip()
                    prompt = str(data.get("prompt") or "").strip()
                    if not spec_id:
                        self._send_json(400, {"error": "Missing spec_id"})
                        return
                    if not prompt:
                        self._send_json(400, {"error": "Missing prompt"})
                        return
                    try:
                        result_payload = run_task(
                            spec_id=spec_id,
                            prompt=prompt,
                            workspace_root=current_root,
                            rattel_url=str(data.get("rattel_url") or "http://127.0.0.1:8765").strip(),
                            use_demo=data.get("use_demo"),
                            scenario=str(data.get("scenario") or "normal_fix"),
                            call_rattel=bool(data.get("call_rattel", True)),
                            run_tests=bool(data.get("run_tests", True)),
                            keep_spec=bool(data.get("keep_spec", False)),
                            timeout_s=int(data.get("timeout_s") or 900),
                            on_spec_loaded=lambda s: state.__setitem__("active_spec", s),
                            on_spec_unloaded=lambda: state.__setitem__("active_spec", None),
                        )
                    except SpecValidationError as exc:
                        self._send_json(400, {"error": str(exc)})
                        return
                    self._send_json(200, result_payload)
                    return
                finally:
                    _RUN_LOCK.release()

            if self.path == "/api/gen-tests":
                from .spec import SpecValidationError
                from .test_gen import generate_spec_tests

                spec_id = str(data.get("spec_id") or "").strip()
                if not spec_id:
                    self._send_json(400, {"error": "Missing spec_id"})
                    return
                mode = str(data.get("mode") or "ast").strip().lower()
                if mode not in {"ast", "carbon"}:
                    self._send_json(400, {"error": f"Invalid mode: {mode!r} (expected 'ast' or 'carbon')"})
                    return
                prompt = str(data.get("prompt") or "").strip()
                lock_spec = bool(data.get("lock_spec", True))
                try:
                    gen_payload = generate_spec_tests(
                        spec_id=spec_id,
                        workspace_root=current_root,
                        mode=mode,
                        prompt=prompt,
                        lock_spec=lock_spec,
                    )
                except (SpecValidationError, ValueError, FileNotFoundError, OSError) as exc:
                    self._send_json(400, {"error": str(exc)})
                    return
                self._send_json(200, gen_payload)
                return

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
