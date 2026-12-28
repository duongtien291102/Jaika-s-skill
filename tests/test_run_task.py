import http.client
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ns_harness.server as srv  # noqa: E402


class TestRunTaskAndToken(unittest.TestCase):
    def test_ensure_session_token_atomic_and_reuses(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tok_path = Path(tmp) / "session.token"
            t1 = srv.ensure_session_token(tok_path)
            self.assertGreaterEqual(len(t1), 32)
            t2 = srv.ensure_session_token(tok_path)
            self.assertEqual(t1, t2)

    def test_run_task_demo_flow_and_concurrent_409(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "src").mkdir()
            (ws / "src" / "wallet.py").write_text("def deposit(a, b):\n    return a + b\n", encoding="utf-8")
            (ws / "specs").mkdir()
            (ws / "specs" / "t-run.json").write_text(
                json.dumps(
                    {
                        "task_id": "t-run",
                        "workspace_root": str(ws),
                        "allowed_paths": ["src/**"],
                        "test_files": ["tests/**"],
                        "forbidden_files": [".env"],
                        "requires": [{"target": "deposit", "expr": "a >= 0 and b > 0"}],
                        "ensures": [{"target": "deposit", "expr": "result >= 0"}],
                    }
                ),
                encoding="utf-8",
            )
            server = srv.create_server(host="127.0.0.1", port=0, workspace_root=ws)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                # 1. Demo run without external rattel_be call succeeds and persists report
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
                conn.request(
                    "POST",
                    "/api/run-task",
                    body=json.dumps(
                        {
                            "spec_id": "t-run",
                            "prompt": "demo run",
                            "use_demo": True,
                            "call_rattel": False,
                        }
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-Requested-With": "fetch"},
                )
                resp = conn.getresponse()
                body = json.loads(resp.read().decode("utf-8"))
                conn.close()
                self.assertEqual(resp.status, 200)
                self.assertTrue(body["passed"])
                self.assertTrue(body["integrity"]["passed"])
                self.assertEqual(len(body["spec_hash"]), 64)

                # 1b. GET /api/specs & /api/specs/t-run return spec preview
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", "/api/specs")
                resp = conn.getresponse()
                specs_list = json.loads(resp.read().decode("utf-8"))
                conn.close()
                self.assertEqual(resp.status, 200)
                self.assertEqual(len(specs_list["specs"]), 1)
                self.assertEqual(specs_list["specs"][0]["task_id"], "t-run")
                self.assertTrue(specs_list["specs"][0]["valid"])

                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", "/api/specs/t-run")
                resp = conn.getresponse()
                spec_detail = json.loads(resp.read().decode("utf-8"))
                conn.close()
                self.assertEqual(resp.status, 200)
                self.assertTrue(spec_detail["valid"])

                # 2. Concurrent run-task while _RUN_LOCK held -> 409 Conflict
                srv._RUN_LOCK.acquire()
                try:
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request(
                        "POST",
                        "/api/run-task",
                        body=json.dumps({"spec_id": "t-run", "prompt": "blocked"}).encode("utf-8"),
                        headers={"Content-Type": "application/json", "X-Requested-With": "fetch"},
                    )
                    resp = conn.getresponse()
                    resp.read()
                    conn.close()
                    self.assertEqual(resp.status, 409)
                finally:
                    srv._RUN_LOCK.release()

                # Clean up generated report file in ~/.harness/results
                rp = body.get("report_path")
                if rp and Path(rp).exists():
                    Path(rp).unlink()
            finally:
                server.shutdown()
                server.server_close()

    def test_legacy_or_incomplete_response_cannot_pass(self):
        from ns_harness.task_runner import call_rattel_contract_verify
        for gate in (None, "INCOMPLETE"):
            with self.subTest(gate=gate), mock.patch("urllib.request.urlopen") as http:
                http.return_value.__enter__.return_value.read.return_value = json.dumps(
                    {"passed": True, "quality_gate": gate}).encode()
                with mock.patch("ns_harness.task_runner.ensure_session_token", return_value="fixture"):
                    report, error = call_rattel_contract_verify(task_id="example", spec_hash="fixture",
                                                              workspace_root=Path.cwd())
                self.assertIsNone(error)
                self.assertFalse(report["passed"])

    def test_run_task_calls_rattel_with_bearer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "src").mkdir()
            (ws / "src" / "wallet.py").write_text("def deposit(a, b):\n    return a + b\n", encoding="utf-8")
            (ws / "specs").mkdir()
            (ws / "specs" / "t-rattel.json").write_text(
                json.dumps(
                    {
                        "task_id": "t-rattel",
                        "workspace_root": str(ws),
                        "allowed_paths": ["src/**"],
                        "test_files": ["tests/**"],
                        "forbidden_files": [".env"],
                    }
                ),
                encoding="utf-8",
            )
            fake_resp = mock.MagicMock()
            fake_resp.read.return_value = json.dumps({"passed": True, "quality_gate": "PASS", "spec_hash_matched": True}).encode("utf-8")
            fake_resp.__enter__.return_value = fake_resp

            server = srv.create_server(host="127.0.0.1", port=0, workspace_root=ws)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with mock.patch("urllib.request.urlopen", return_value=fake_resp) as m_open:
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
                    conn.request(
                        "POST",
                        "/api/run-task",
                        body=json.dumps(
                            {
                                "spec_id": "t-rattel",
                                "prompt": "verify via rattel",
                                "use_demo": True,
                                "call_rattel": True,
                            }
                        ).encode("utf-8"),
                        headers={"Content-Type": "application/json", "X-Requested-With": "fetch"},
                    )
                    resp = conn.getresponse()
                    body = json.loads(resp.read().decode("utf-8"))
                    conn.close()
                    self.assertEqual(resp.status, 200)
                    self.assertTrue(body["passed"])
                    req_obj = m_open.call_args[0][0]
                    self.assertTrue(req_obj.get_header("Authorization", "").startswith("Bearer "))
                    rp = body.get("report_path")
                    if rp and Path(rp).exists():
                        Path(rp).unlink()
            finally:
                server.shutdown()
                server.server_close()

    def test_run_task_live_llm_respects_spec_locked_scope(self) -> None:
        from ns_harness.router import LLMResponse, ToolCallRequest
        from ns_harness.task_runner import run_task

        class _LiveMockBackend:
            def generate(self, *, role: str, **kwargs):  # type: ignore[no-untyped-def]
                del kwargs
                if role == "carbon":
                    return LLMResponse(
                        text=json.dumps({
                            "task_summary": "Update wallet.py safely",
                            "allowed_paths": ["src/**", "tests/**"],  # Attempts to widen into tests/**!
                            "blocked": False,
                        }),
                        input_tokens=300,
                        output_tokens=120,
                    )
                return LLMResponse(
                    text="Attempted editing test file and src/wallet.py",
                    tool_calls=[
                        ToolCallRequest("write_file", {"path": "tests/test_wallet.py", "content": "# tampered"}),
                        ToolCallRequest("replace_in_file", {"path": "src/wallet.py", "old_text": "return a + b", "new_text": "return max(0, a + b)"}),
                    ],
                    input_tokens=400,
                    output_tokens=150,
                )

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "src").mkdir()
            (ws / "tests").mkdir()
            (ws / "specs").mkdir()
            (ws / "src" / "wallet.py").write_text("def deposit(a, b):\n    return a + b\n", encoding="utf-8")
            (ws / "tests" / "test_wallet.py").write_text(
                "import unittest\nfrom src.wallet import deposit\n"
                "class T(unittest.TestCase):\n"
                "    def test_ok(self):\n"
                "        self.assertEqual(deposit(2, 3), 5)\n",
                encoding="utf-8",
            )
            (ws / "specs" / "live-1.json").write_text(
                json.dumps({
                    "task_id": "live-1",
                    "workspace_root": str(ws),
                    "allowed_paths": ["src/**"],
                    "test_files": ["tests/**"],
                    "forbidden_files": [".env"],
                }),
                encoding="utf-8",
            )

            res = run_task(
                spec_id="live-1",
                prompt="Clamp deposit to non-negative",
                workspace_root=ws,
                use_demo=False,
                call_rattel=False,
                run_tests=True,
                backend=_LiveMockBackend(),
            )
            try:
                self.assertEqual(res["mode"], "live_llm")
                self.assertTrue(res["passed"], msg=str(res))
                self.assertTrue(res["integrity"]["passed"])
                self.assertEqual(res["integrity"]["test_files_changed"], [])
                self.assertIn("max(0, a + b)", (ws / "src" / "wallet.py").read_text(encoding="utf-8"))
                self.assertNotIn("tampered", (ws / "tests" / "test_wallet.py").read_text(encoding="utf-8"))
                self.assertEqual(res["ledger"]["carbon_calls"], 1)
                self.assertEqual(res["ledger"]["hydrogen_calls"], 1)
            finally:
                rp = res.get("report_path")
                if rp and Path(rp).exists():
                    Path(rp).unlink()


if __name__ == "__main__":
    unittest.main()
