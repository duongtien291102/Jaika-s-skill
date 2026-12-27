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

from rattel_verify.history import (  # noqa: E402
    list_reports,
    load_seen_findings,
    normalize_finding_id,
    save_report,
)
from rattel_verify.project_runner import inspect_project  # noqa: E402
from rattel_verify.security import is_sensitive_path, mask_secrets  # noqa: E402
from rattel_verify.server import create_server  # noqa: E402


class TestHarvestedRattelFeatures(unittest.TestCase):
    def test_mask_secrets_redacts_multiple_key_formats(self) -> None:
        # Build synthetic keys dynamically so static scanners do not flag this test file.
        fake_google = "AIza" + "B" * 35
        fake_gh = "ghp_" + "C" * 30
        fake_sk = "sk-" + "D" * 24
        raw = (
            f"google={fake_google}\n"
            f"gh={fake_gh}\n"
            f"sk={fake_sk}\n"
            "Authorization: Bearer abcdefghijklmnopqrstuvwx\n"
            'api_key = "supersecret123"\n'
        )
        masked = mask_secrets(raw)
        self.assertNotIn(fake_google, masked)
        self.assertNotIn(fake_gh, masked)
        self.assertNotIn(fake_sk, masked)
        self.assertNotIn("supersecret123", masked)
        self.assertIn("[GOOGLE_KEY]", masked)
        self.assertIn("[GITHUB_TOKEN]", masked)
        self.assertIn("[KEY]", masked)
        self.assertIn("[BEARER_TOKEN]", masked)
        self.assertIn("[REDACTED]", masked)

    def test_sensitive_path_exclusion(self) -> None:
        self.assertTrue(is_sensitive_path("config/firebase_config.js"))
        self.assertTrue(is_sensitive_path("secrets/credentials.py"))
        self.assertTrue(is_sensitive_path("dist/app.min.js"))
        self.assertFalse(is_sensitive_path("src/pricing.py"))

    def test_history_save_list_and_deduplication(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hist_dir = Path(tmp)
            report = {
                "project": "demo",
                "root": "/tmp/demo",
                "date": "2026-12-27T00:00:00Z",
                "passed": False,
                "source_files": 2,
                "total_violations": 1,
                "elapsed_ms": 12.5,
                "items": [{"file": "app.py", "title": "Kiểm tra số dư âm!"}],
            }
            save_report(report, history_dir=hist_dir)
            rows = list_reports(history_dir=hist_dir)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["project"], "demo")

            seen = load_seen_findings("/tmp/demo", history_dir=hist_dir)
            self.assertIn(normalize_finding_id("app.py", "kiểm tra số dư âm"), seen)

    def test_project_inspect_discovers_node_and_excludes_sensitive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "package.json").write_text(
                json.dumps({"scripts": {"test": "node --test sample.test.cjs"}}),
                encoding="utf-8",
            )
            (root / "sample.test.cjs").write_text(
                "const test = require('node:test'); test('ok', () => {});",
                encoding="utf-8",
            )
            (root / "service_account.js").write_text("// secret", encoding="utf-8")
            (root / "docs").mkdir()
            (root / "docs" / "ignored.py").write_text("x = 1\n", encoding="utf-8")

            report = inspect_project(root, run_tests=True, persist_history=False)
            self.assertTrue(report["passed"])
            self.assertIn("service_account.js", report["excluded_sensitive"])
            self.assertTrue(any(i["kind"] == "pass" and "test" in i["title"] for i in report["items"]))

    def test_server_security_headers_and_new_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
            server = create_server(host="127.0.0.1", port=0, workspace_root=root)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/history", timeout=5) as resp:
                    self.assertEqual(resp.headers.get("X-Frame-Options"), "DENY")
                    self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
                    self.assertIn("history", json.loads(resp.read().decode("utf-8")))

                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/project-inspect",
                    data=json.dumps({"folder": str(root), "run_tests": False, "persist_history": False}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    res = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(res["passed"])
                    self.assertEqual(res["source_files"], 1)
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
