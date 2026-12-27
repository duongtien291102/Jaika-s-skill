import http.client
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rattel_verify.server import create_server  # noqa: E402


def _parse_sse_events(raw_text: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for frame in raw_text.split("\n\n"):
        if not frame.strip():
            continue
        event_name = "message"
        data_str = ""
        for line in frame.splitlines():
            if line.startswith("event:"):
                event_name = line[6:].strip()
            elif line.startswith("data:"):
                data_str += line[5:].strip()
        if data_str:
            events.append((event_name, json.loads(data_str)))
    return events


class TestRattleSSEAndCancel(unittest.TestCase):
    def test_stream_csrf_and_cancel_unknown_job(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            server = create_server(host="127.0.0.1", port=0, workspace_root=Path(tmp))
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                # 1. Missing X-Requested-With -> 403 cleanly (no WinError 10053)
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request(
                    "POST",
                    "/api/project-inspect-stream",
                    body=b"{}",
                    headers={"Content-Type": "application/json"},
                )
                resp = conn.getresponse()
                resp.read()
                conn.close()
                self.assertEqual(resp.status, 403)

                # 2. Cancel unknown job_id -> 404
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request(
                    "POST",
                    "/api/cancel",
                    body=json.dumps({"job_id": "nonexistent"}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-Requested-With": "fetch"},
                )
                resp = conn.getresponse()
                resp.read()
                conn.close()
                self.assertEqual(resp.status, 404)

                # 3. GET /api/jobs returns empty active list
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", "/api/jobs")
                resp = conn.getresponse()
                jobs_body = json.loads(resp.read().decode("utf-8"))
                conn.close()
                self.assertEqual(resp.status, 200)
                self.assertEqual(jobs_body["jobs"], [])
            finally:
                server.shutdown()
                server.server_close()

    def test_stream_project_inspect_emits_started_log_done(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "package.json").write_text(
                json.dumps({"scripts": {"test": "node --test ok.test.cjs"}}),
                encoding="utf-8",
            )
            (root / "ok.test.cjs").write_text(
                "const test = require('node:test'); test('sse-ok', () => {});",
                encoding="utf-8",
            )
            server = create_server(host="127.0.0.1", port=0, workspace_root=root)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
                conn.request(
                    "POST",
                    "/api/project-inspect-stream",
                    body=json.dumps({"folder": str(root), "run_tests": True, "persist_history": False}).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "X-Requested-With": "fetch",
                        "Origin": "http://127.0.0.1:5174",
                    },
                )
                resp = conn.getresponse()
                self.assertEqual(resp.status, 200)
                self.assertIn("text/event-stream", resp.getheader("Content-Type") or "")
                self.assertEqual(resp.getheader("X-Accel-Buffering"), "no")
                raw = resp.read().decode("utf-8")
                conn.close()

                events = _parse_sse_events(raw)
                names = [n for n, _ in events]
                self.assertIn("started", names)
                self.assertIn("log", names)
                self.assertIn("done", names)
                done_payload = next(p for n, p in events if n == "done")
                self.assertTrue(done_payload["passed"])
                self.assertFalse(done_payload["cancelled"])
                self.assertEqual(done_payload["rc"], 0)
            finally:
                server.shutdown()
                server.server_close()

    def test_stream_cancel_mid_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "package.json").write_text(
                json.dumps({"scripts": {"test": "node --test slow.test.cjs"}}),
                encoding="utf-8",
            )
            (root / "slow.test.cjs").write_text(
                "const test = require('node:test');\n"
                "test('slow', async () => {\n"
                "  console.log('STARTED_SLOW_TEST');\n"
                "  await new Promise((r) => setTimeout(r, 30000));\n"
                "});\n",
                encoding="utf-8",
            )
            server = create_server(host="127.0.0.1", port=0, workspace_root=root)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                t0 = time.monotonic()
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
                conn.request(
                    "POST",
                    "/api/project-inspect-stream",
                    body=json.dumps({"folder": str(root), "run_tests": True, "persist_history": False}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-Requested-With": "fetch"},
                )
                resp = conn.getresponse()
                self.assertEqual(resp.status, 200)

                job_id = None
                collected = ""
                while True:
                    line = resp.readline().decode("utf-8", errors="replace")
                    if not line:
                        break
                    collected += line
                    if job_id is None and '"job_id"' in line and line.startswith("data:"):
                        payload = json.loads(line[5:].strip())
                        job_id = payload.get("job_id")
                        # Cancel immediately after started event
                        c_conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                        c_conn.request(
                            "POST",
                            "/api/cancel",
                            body=json.dumps({"job_id": job_id}).encode("utf-8"),
                            headers={"Content-Type": "application/json", "X-Requested-With": "fetch"},
                        )
                        c_resp = c_conn.getresponse()
                        c_body = json.loads(c_resp.read().decode("utf-8"))
                        c_conn.close()
                        self.assertEqual(c_resp.status, 200)
                        self.assertTrue(c_body["cancelled"])
                conn.close()

                elapsed = time.monotonic() - t0
                self.assertLess(elapsed, 10.0, f"Cancel took too long: {elapsed:.2f}s")
                events = _parse_sse_events(collected)
                done_payload = next(p for n, p in events if n == "done")
                self.assertTrue(done_payload["cancelled"])
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
