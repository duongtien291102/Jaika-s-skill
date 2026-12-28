import hashlib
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

from rattel_verify.server import _compute_spec_canonical_hash, create_server  # noqa: E402


class TestContractVerifyAuth(unittest.TestCase):
    def test_contract_verify_auth_hash_and_success(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "src").mkdir()
            (ws / "src" / "wallet.py").write_text("def deposit(a, b):\n    return a + b\n", encoding="utf-8")
            (ws / "specs").mkdir()
            spec_data = {
                "task_id": "t-auth",
                "workspace_root": str(ws),
                "allowed_paths": ["src/**"],
                "test_files": ["tests/**"],
                "forbidden_files": [".env"],
            }
            (ws / "specs" / "t-auth.json").write_text(json.dumps(spec_data), encoding="utf-8")
            spec_hash = _compute_spec_canonical_hash(spec_data)

            server = create_server(host="127.0.0.1", port=0, workspace_root=ws)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                def _call(body: dict, auth: str | None = None) -> tuple[int, dict]:
                    headers = {"Content-Type": "application/json"}
                    if auth is not None:
                        headers["Authorization"] = auth
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                    conn.request("POST", "/api/contract-verify", body=json.dumps(body).encode("utf-8"), headers=headers)
                    resp = conn.getresponse()
                    out = json.loads(resp.read().decode("utf-8"))
                    conn.close()
                    return resp.status, out

                payload = {
                    "task_id": "t-auth",
                    "spec_hash": spec_hash,
                    "workspace_root": str(ws),
                    "run_tests": False,
                    "persist_history": False,
                }

                # 1. Token not initialized -> 503
                with mock.patch("rattel_verify.server._load_session_token", return_value=None):
                    code, _ = _call(payload, auth="Bearer anything")
                    self.assertEqual(code, 503)

                with mock.patch("rattel_verify.server._load_session_token", return_value="secret-tok-1234567890"):
                    # 2. Missing / wrong token -> 401
                    self.assertEqual(_call(payload, auth=None)[0], 401)
                    self.assertEqual(_call(payload, auth="Bearer wrong")[0], 401)

                    # 3. Traversal task_id -> 400
                    bad_id = dict(payload, task_id="../evil")
                    self.assertEqual(_call(bad_id, auth="Bearer secret-tok-1234567890")[0], 400)

                    # 4. Missing spec -> 404
                    missing = dict(payload, task_id="does-not-exist")
                    self.assertEqual(_call(missing, auth="Bearer secret-tok-1234567890")[0], 404)

                    # 5. spec_hash mismatch -> 409
                    bad_hash = dict(payload, spec_hash=hashlib.sha256(b"tampered").hexdigest())
                    self.assertEqual(_call(bad_hash, auth="Bearer secret-tok-1234567890")[0], 409)

                    # 6. Valid Bearer + matching hash -> 200
                    code, body = _call(payload, auth="Bearer secret-tok-1234567890")
                    self.assertEqual(code, 200)
                    self.assertFalse(body["passed"])
                    self.assertEqual(body["quality_gate"], "INCOMPLETE")
                    self.assertTrue(body["spec_hash_matched"])
                    self.assertEqual(body["spec_evaluation"]["status"], "NO_SPEC_OBLIGATIONS")
                    self.assertEqual(body["spec_evaluation"]["evaluated_count"], 0)
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
