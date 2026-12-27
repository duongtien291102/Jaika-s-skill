import http.client
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ns_harness.backends import DemoSimulationBackend  # noqa: E402
from ns_harness.policy import NegativeSpacePolicy, TokenBudgetPolicy  # noqa: E402
from ns_harness.router import BudgetExceededError, DualModelHarness, LLMResponse  # noqa: E402
from ns_harness.server import create_server  # noqa: E402


class _TinyBudgetBackend:
    def generate(self, **kwargs):  # type: ignore[no-untyped-def]
        del kwargs
        return LLMResponse(
            text=json.dumps({"task_summary": "x", "allowed_paths": ["a.py"], "blocked": False}),
            input_tokens=5000,
            output_tokens=5000,
        )


class TestRouterAndServer(unittest.TestCase):
    def test_dual_model_normal_fix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            harness = DualModelHarness(root, DemoSimulationBackend(mode="normal_fix"))
            result = harness.run_task("Implement safe_discount", run_tests=True)
            self.assertTrue(result.success)
            self.assertEqual(result.escalations, 0)
            self.assertEqual(result.ledger.carbon_calls, 1)
            self.assertEqual(result.ledger.hydrogen_calls, 2)
            self.assertGreater(result.ledger.estimated_quota_savings_pct, 40.0)
            self.assertFalse((root / ".agents" / "active_scope.json").exists())

    def test_dual_model_carbon_escalation_after_two_failures(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            harness = DualModelHarness(root, DemoSimulationBackend(mode="carbon_escalation"))
            result = harness.run_task("Implement safe_discount", run_tests=True)
            self.assertTrue(result.success)
            self.assertEqual(result.escalations, 1)
            self.assertEqual(result.ledger.carbon_calls, 2)
            self.assertEqual(result.ledger.hydrogen_calls, 4)

    def test_budget_exceeded_hard_cap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tight_policy = NegativeSpacePolicy(budget=TokenBudgetPolicy(max_total_tokens=100))
            harness = DualModelHarness(root, _TinyBudgetBackend(), policy=tight_policy)
            with self.assertRaises(BudgetExceededError):
                harness.run_task("Too expensive", run_tests=False)

    def test_http_api_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            server = create_server(host="127.0.0.1", port=0, workspace_root=Path(tmp))
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as resp:
                    self.assertEqual(json.loads(resp.read().decode("utf-8"))["service"], "haness_be")

                guard_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/guard-check",
                    data=json.dumps({"kind": "path_write", "target": ".env"}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-Requested-With": "fetch"},
                    method="POST",
                )
                with urllib.request.urlopen(guard_req, timeout=5) as resp:
                    gd = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(gd["decision"], "deny")
                    self.assertEqual(gd["tokens_used"], 0)

                sim_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/simulate",
                    data=json.dumps({"scenario": "carbon_escalation"}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-Requested-With": "fetch"},
                    method="POST",
                )
                with urllib.request.urlopen(sim_req, timeout=10) as resp:
                    sim = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(sim["success"])
                    self.assertEqual(sim["escalations"], 1)
            finally:
                server.shutdown()
                server.server_close()

    def test_security_guards_csrf_origin_body_and_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            server = create_server(host="127.0.0.1", port=0, workspace_root=Path(tmp))
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                # 1. Missing X-Requested-With -> 403
                no_xrw = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/scope",
                    data=b'{"action":"clear"}',
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(no_xrw, timeout=5)
                self.assertEqual(ctx.exception.code, 403)

                # 2. Disallowed Origin -> 403
                bad_origin = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/scope",
                    data=b'{"action":"clear"}',
                    headers={
                        "Content-Type": "application/json",
                        "X-Requested-With": "fetch",
                        "Origin": "https://evil.example",
                    },
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(bad_origin, timeout=5)
                self.assertEqual(ctx.exception.code, 403)

                # 3. Oversized Content-Length (>256 KB) -> 413
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.putrequest("POST", "/api/guard-check")
                conn.putheader("Content-Type", "application/json")
                conn.putheader("X-Requested-With", "fetch")
                conn.putheader("Content-Length", str(300 * 1024))
                conn.endheaders()
                resp = conn.getresponse()
                resp.read()
                conn.close()
                self.assertEqual(resp.status, 413)

                # 4. Forbidden system directory -> 400
                bad_dir = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/workspace",
                    data=json.dumps({"path": "C:/Windows"}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-Requested-With": "fetch"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(bad_dir, timeout=5)
                self.assertEqual(ctx.exception.code, 400)

                # 5. OPTIONS preflight for allowed FE origin -> 204 + reflected CORS headers
                opt_conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                opt_conn.request(
                    "OPTIONS",
                    "/api/scope",
                    headers={
                        "Origin": "http://127.0.0.1:5173",
                        "Access-Control-Request-Method": "POST",
                        "Access-Control-Request-Headers": "content-type, x-requested-with",
                    },
                )
                opt_resp = opt_conn.getresponse()
                opt_resp.read()
                opt_conn.close()
                self.assertEqual(opt_resp.status, 204)
                self.assertEqual(opt_resp.getheader("Access-Control-Allow-Origin"), "http://127.0.0.1:5173")
                self.assertEqual(opt_resp.getheader("Access-Control-Max-Age"), "600")
            finally:
                server.shutdown()
                server.server_close()

    def test_spec_load_locks_scope_and_blocks_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "src").mkdir()
            (ws / "src" / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
            (ws / "specs").mkdir()
            (ws / "specs" / "t1.json").write_text(
                json.dumps(
                    {
                        "task_id": "t1",
                        "workspace_root": str(ws),
                        "allowed_paths": ["src/**"],
                        "test_files": ["tests/**"],
                        "forbidden_files": [".env"],
                        "requires": [{"target": "add", "expr": "a >= 0 and b >= 0"}],
                        "ensures": [{"target": "add", "expr": "result >= 0"}],
                    }
                ),
                encoding="utf-8",
            )
            server = create_server(host="127.0.0.1", port=0, workspace_root=ws)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                load_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/spec/load",
                    data=json.dumps({"task_id": "t1"}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-Requested-With": "fetch"},
                    method="POST",
                )
                with urllib.request.urlopen(load_req, timeout=5) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(payload["active_scope"]["spec_locked"])
                    self.assertTrue(len(payload["active_scope"]["spec_hash"]) == 64)

                # /api/scope must return 409 Conflict when spec is loaded
                override_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/scope",
                    data=json.dumps({"allowed_paths": ["tests/**"]}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-Requested-With": "fetch"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(override_req, timeout=5)
                self.assertEqual(ctx.exception.code, 409)

                # /api/spec/unload unlocks
                unload_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/spec/unload",
                    data=json.dumps({"confirm": True}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-Requested-With": "fetch"},
                    method="POST",
                )
                with urllib.request.urlopen(unload_req, timeout=5) as resp:
                    self.assertIsNone(json.loads(resp.read().decode("utf-8"))["active_scope"])
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
