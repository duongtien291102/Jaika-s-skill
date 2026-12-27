"""HTTP JSON API server for the Carbon + Hydrogen Harness Web Dashboard (`haness_fe`)."""

from __future__ import annotations

import json
import tempfile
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


def make_handler(workspace_root: Path) -> type[BaseHTTPRequestHandler]:
    state: dict[str, Any] = {"latest_simulation": None}

    class HarnessAPIHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_json(self, code: int, payload: dict[str, Any]) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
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
                self._send_json(200, {"status": "ok", "service": "haness_be", "version": "0.1.0"})
                return
            if self.path == "/api/state":
                policy = load_policy(workspace_root)
                scope = load_active_scope(workspace_root)
                self._send_json(200, {
                    "workspace": str(workspace_root),
                    "policy": policy.to_dict(),
                    "active_scope": scope.to_dict() if scope else None,
                    "latest_simulation": state["latest_simulation"],
                })
                return
            self._send_json(404, {"error": f"Unknown endpoint: {self.path}"})

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length") or "0")
            body = self.rfile.read(length).decode("utf-8", errors="replace") if length > 0 else "{}"
            try:
                data = json.loads(body) if body.strip() else {}
            except json.JSONDecodeError as exc:
                self._send_json(400, {"error": f"Invalid JSON: {exc.msg}"})
                return

            policy = load_policy(workspace_root)
            scope = load_active_scope(workspace_root)

            if self.path == "/api/guard-check":
                kind = str(data.get("kind") or "path_write")
                target = str(data.get("target") or "")
                if kind == "command":
                    decision, reason = check_command(target, workspace_root, policy)
                elif kind == "path_read":
                    decision, reason = check_path_access(target, workspace_root, policy, scope=scope, mode="read")
                else:
                    decision, reason = check_path_access(target, workspace_root, policy, scope=scope, mode="write")
                self._send_json(200, {"kind": kind, "target": target, "decision": decision, "reason": reason, "tokens_used": 0})
                return

            if self.path == "/api/scope":
                action = str(data.get("action") or "set")
                if action == "clear":
                    clear_active_scope(workspace_root)
                    self._send_json(200, {"active_scope": None})
                    return
                new_scope = ActiveScope(
                    task=str(data.get("task") or "Scoped task"),
                    allowed_paths=[str(p).strip() for p in (data.get("allowed_paths") or []) if str(p).strip()],
                    invariants=[str(i).strip() for i in (data.get("invariants") or []) if str(i).strip()],
                )
                save_active_scope(workspace_root, new_scope)
                self._send_json(200, {"active_scope": new_scope.to_dict()})
                return

            if self.path == "/api/verify":
                run_tests = bool(data.get("run_tests", True))
                report = run_verification(workspace_root, run_tests=run_tests)
                self._send_json(200, report.to_dict())
                return

            if self.path == "/api/simulate":
                scenario = str(data.get("scenario") or "normal_fix")
                sim = run_isolated_simulation(scenario)
                state["latest_simulation"] = sim
                self._send_json(200, sim)
                return

            self._send_json(404, {"error": f"Unknown endpoint: {self.path}"})

    return HarnessAPIHandler


def create_server(host: str = "127.0.0.1", port: int = 8766, workspace_root: Path | None = None) -> ThreadingHTTPServer:
    root = (workspace_root or Path.cwd()).resolve()
    return ThreadingHTTPServer((host, port), make_handler(root))
