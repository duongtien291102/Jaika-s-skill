"""INTERNAL_REGRESSION_TEST for Haness spec obligations via the Rattel HTTP API."""
import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch

from rattel_verify.server import _compute_spec_canonical_hash, create_server


class SpecGateRegression(unittest.TestCase):
    def test_unchecked_spec_cannot_pass_with_green_tests(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"RATTEL_TRUSTED_PROJECT": tmp}):
            root = Path(tmp)
            (root / "specs").mkdir()
            (root / "tests").mkdir()
            (root / "tests/test_math.py").write_text("import unittest\nclass T(unittest.TestCase):\n def test_sum(self): self.assertEqual(2+2,4)")
            spec = {"task_id": "audit", "ensures": [{"target": "sum", "expr": "result == 4"}]}
            (root / "specs/audit.json").write_text(json.dumps(spec))
            server = create_server(host="127.0.0.1", port=0, workspace_root=root)
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                request = urllib.request.Request(
                    f"http://127.0.0.1:{server.server_port}/api/contract-verify",
                    data=json.dumps({"task_id":"audit","workspace_root":tmp,"spec_hash":_compute_spec_canonical_hash(spec),
                                     "persist_history":True}).encode(),
                    headers={"Authorization":"Bearer fixture", "Content-Type":"application/json"})
                history_dir = root / "history"
                with patch("rattel_verify.server._load_session_token", return_value="fixture"), patch(
                    "rattel_verify.history.DEFAULT_HISTORY_DIR", history_dir
                ):
                    with urllib.request.urlopen(request,timeout=10) as response:
                        result=json.load(response)
                self.assertEqual(result["inspect_report"]["test_status"], "PASS")
                self.assertEqual(result["quality_gate"], "INCOMPLETE")
                self.assertFalse(result["passed"])
                expected = {"status": "SPEC_OBLIGATIONS_NOT_EVALUATED", "evaluated_count": 0,
                            "declared_counts": {"requires": 0, "ensures": 1, "invariants": 0}}
                expected.update(total=1, proven=0, violated=0, domain_checked=0, unsupported=1, unverified=0,
                                obligations=[dict(section="ensures", index=0, status="UNSUPPORTED")])
                self.assertEqual(result["spec_evaluation"], expected)
                from rattel_verify.history import list_reports
                self.assertEqual(list_reports(history_dir)[0]["spec_evaluation"], expected)
                saved = json.loads(Path(result["report_path"]).read_text(encoding="utf-8"))
                self.assertEqual(saved["spec_evaluation"], expected)
                from rattel_verify.history import evidence_state
                import hashlib
                hashes = result["inspect_report"]["evidence"]["file_sha256"]
                self.assertEqual(hashes["tests/test_math.py"], hashlib.sha256((root/"tests/test_math.py").read_bytes()).hexdigest())
                self.assertEqual(saved["evidence"]["file_sha256"], hashes)
                self.assertEqual(evidence_state(saved), "CURRENT")
                (root/"specs/audit.json").write_text("{}")
                self.assertEqual(evidence_state(saved), "STALE")
            finally:
                server.shutdown()
                server.server_close()
                worker.join()
