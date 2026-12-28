import json
import os
import sys
import tempfile
from unittest.mock import patch
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rattel_verify.history import (  # noqa: E402
    list_reports,
    load_seen_findings,
    normalize_finding_id,
    save_report,
)
from rattel_verify.project_runner import (  # noqa: E402
    UnsafeTestCommandError,
    _build_safe_env,
    _resolve_node_test_cmd,
    inspect_project,
)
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
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"RATTEL_TRUSTED_PROJECT": tmp}):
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
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"RATTEL_TRUSTED_PROJECT": tmp}):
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
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"RATTEL_TRUSTED_PROJECT": tmp}):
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
                    headers={"Content-Type": "application/json", "X-Requested-With": "fetch"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    res = json.loads(resp.read().decode("utf-8"))
                    self.assertFalse(res["passed"])
                    self.assertEqual(res["quality_gate"], "INCOMPLETE")
                    self.assertEqual(res["source_files"], 1)
            finally:
                server.shutdown()
                server.server_close()

    def test_node_runner_resolution_and_env_allowlist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"RATTEL_TRUSTED_PROJECT": tmp}):
            root = Path(tmp)
            cmd = _resolve_node_test_cmd(root, 'node --test "test/**/*.test.ts"')
            self.assertEqual(cmd, ["node", "--test", "test/**/*.test.ts"])

            cmd_npx = _resolve_node_test_cmd(root, 'npx node --test "test/**/*.test.ts"')
            self.assertEqual(cmd_npx, ["node", "--test", "test/**/*.test.ts"])

            with self.assertRaises(UnsafeTestCommandError):
                _resolve_node_test_cmd(root, "node --test")

            with self.assertRaises(UnsafeTestCommandError):
                _resolve_node_test_cmd(root, "node --test a.js && curl evil.example")

            with self.assertRaises(UnsafeTestCommandError):
                _resolve_node_test_cmd(root, "custom-script --flag")

        with mock.patch.dict(
            os.environ,
            {
                "PATH": os.environ.get("PATH", ""),
                "GEMINI_API_KEY": "secret-g",
                "GITHUB_TOKEN": "secret-gh",
                "AWS_SECRET_ACCESS_KEY": "secret-aws",
                "NPM_TOKEN": "secret-npm",
            },
            clear=False,
        ):
            safe = _build_safe_env()
            self.assertEqual(safe.get("NODE_ENV"), "test")
            self.assertEqual(safe.get("CI"), "true")
            self.assertNotIn("GEMINI_API_KEY", safe)
            self.assertNotIn("GITHUB_TOKEN", safe)
            self.assertNotIn("AWS_SECRET_ACCESS_KEY", safe)
            self.assertNotIn("NPM_TOKEN", safe)

    def test_security_guards_csrf_origin_body_folder_and_cooldown(self) -> None:
        import rattel_verify.server as srv

        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"RATTEL_TRUSTED_PROJECT": tmp}):
            server = create_server(host="127.0.0.1", port=0, workspace_root=Path(tmp))
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                # 1. Missing X-Requested-With -> 403
                no_xrw = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/scan-workspace",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(no_xrw, timeout=5)
                self.assertEqual(ctx.exception.code, 403)

                # 2. Disallowed Origin -> 403
                bad_origin = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/scan-workspace",
                    data=b"{}",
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

                # 3. Forbidden system folder -> 400
                bad_dir = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/project-inspect",
                    data=json.dumps({"folder": "C:/Windows", "run_tests": False}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-Requested-With": "fetch"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(bad_dir, timeout=5)
                self.assertEqual(ctx.exception.code, 400)

                # 4. Cooldown on /api/pick-folder -> 429 on immediate repeat
                with mock.patch.object(srv, "pick_folder_dialog", return_value=("", None)):
                    srv._PICK_LAST = 0.0
                    pick_req = urllib.request.Request(
                        f"http://127.0.0.1:{port}/api/pick-folder",
                        data=b"{}",
                        headers={"Content-Type": "application/json", "X-Requested-With": "fetch"},
                        method="POST",
                    )
                    with urllib.request.urlopen(pick_req, timeout=5) as resp:
                        self.assertEqual(resp.status, 200)
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        urllib.request.urlopen(pick_req, timeout=5)
                    self.assertEqual(ctx.exception.code, 429)

                # 5. OPTIONS preflight for allowed FE origin -> 204 + reflected CORS headers
                import http.client

                opt_conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                opt_conn.request(
                    "OPTIONS",
                    "/api/project-inspect",
                    headers={
                        "Origin": "http://127.0.0.1:5174",
                        "Access-Control-Request-Method": "POST",
                        "Access-Control-Request-Headers": "content-type, x-requested-with",
                    },
                )
                opt_resp = opt_conn.getresponse()
                opt_resp.read()
                opt_conn.close()
                self.assertEqual(opt_resp.status, 204)
                self.assertEqual(opt_resp.getheader("Access-Control-Allow-Origin"), "http://127.0.0.1:5174")
                self.assertEqual(opt_resp.getheader("Access-Control-Max-Age"), "600")
            finally:
                server.shutdown()
                server.server_close()

    def test_python_unittest_discover_without_tests_init_py(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"RATTEL_TRUSTED_PROJECT": tmp}):
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "tests").mkdir()
            (root / "src" / "math_ops.py").write_text("def double(x: int) -> int:\n    return x * 2\n", encoding="utf-8")
            (root / "tests" / "test_math_ops.py").write_text(
                "import unittest\nfrom src.math_ops import double\n"
                "class T(unittest.TestCase):\n"
                "    def test_double(self):\n"
                "        self.assertEqual(double(3), 6)\n",
                encoding="utf-8",
            )
            report = inspect_project(root, run_tests=True, persist_history=False)
            self.assertTrue(report["passed"], msg=str(report["items"]))
            self.assertTrue(any(i["kind"] == "pass" and i["title"] == "python unittest discover" for i in report["items"]))


if __name__ == "__main__":
    unittest.main()
