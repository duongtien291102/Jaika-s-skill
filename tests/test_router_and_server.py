import json
import sys
import tempfile
import threading
import unittest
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
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(guard_req, timeout=5) as resp:
                    gd = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(gd["decision"], "deny")
                    self.assertEqual(gd["tokens_used"], 0)

                sim_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/simulate",
                    data=json.dumps({"scenario": "carbon_escalation"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(sim_req, timeout=10) as resp:
                    sim = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(sim["success"])
                    self.assertEqual(sim["escalations"], 1)
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
