"""Targeted tests based on the public privacy matrix; fixtures and traffic are synthetic."""
from contextlib import closing
import http.client
import json
import os
from pathlib import Path
import tempfile
from threading import Thread
import time
import unittest
from unittest.mock import patch

from rattel_verify.alpha.business import ChildFailure
from rattel_verify.alpha.core import run
from rattel_verify.alpha.integration import request_json
from rattel_verify.alpha.integration_fixture import service
from rattel_verify.alpha.proposals import validate_draft
from rattel_verify.alpha.runner import execute
from rattel_verify.alpha.schema import read_input
from rattel_verify.alpha.synthetic_data import checked_state
from rattel_verify.history import save_report
from rattel_verify.security import approve_ai_context, minimize


class PublicPrivacy(unittest.TestCase):
    def test_PRIV_01_04_sensitive_path_rejected_before_open(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for file in ("connection-strings.json", ".env", "dump.bak", "app.sqlite"):
                with self.subTest(file=file):
                    (root / file).write_text("CANARY_DSN_01")
                    with patch.object(Path, "open", side_effect=AssertionError("protected file opened")):
                        with self.assertRaisesRegex(ValueError, "EXCLUDED_SENSITIVE"):
                            read_input(root, file)

    def test_PRIV_05_07_endpoint_policy(self):
        with patch("rattel_verify.alpha.integration.HTTPConnection", side_effect=AssertionError("network attempted")):
            for target in ("https://outside.invalid", "http://192.0.2.1", "http://placeholder.local"):
                with self.assertRaises(ChildFailure) as exc:
                    request_json(4470, target, None, [time.monotonic() + 1, 2])
                self.assertEqual(exc.exception.reason, "BLOCKED_ENDPOINT")

    def test_PRIV_06_redirect_not_followed(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        class LocalOnly(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.server.count += 1
                self.send_response(302)
                self.send_header("Location", "/other")
                self.end_headers()

        with ThreadingHTTPServer(("127.0.0.1", 0), LocalOnly) as server:
            server.count = 0
            t = Thread(target=server.serve_forever, daemon=True)
            t.start()
            try:
                with self.assertRaises(ChildFailure) as exc:
                    request_json(server.server_port, "ready", None, [time.monotonic() + 2, 2])
                self.assertEqual(exc.exception.reason, "BLOCKED_REDIRECT")
                self.assertEqual(server.count, 1)
            finally:
                server.shutdown()
                t.join()

    def test_PRIV_08_09_path_and_symlink(self):
        with tempfile.TemporaryDirectory() as td:
            parent = Path(td)
            root = parent / "root"
            root.mkdir()
            outside = parent / "outside.py"
            outside.write_text("CANARY_PAT_10")
            with self.assertRaisesRegex(ValueError, "UNSAFE_PATH"):
                read_input(root, "../outside.py")
            try:
                (root / "link.py").symlink_to(outside)
            except OSError:
                self.skipTest("Host does not grant symbolic link creation")
            with patch.object(Path, "open", side_effect=AssertionError("linked file was read")):
                with self.assertRaisesRegex(ValueError, "LINKED_INPUT"):
                    read_input(root, "link.py")

    def test_PRIV_10_12_13_18_history_and_evidence_minimization(self):
        with tempfile.TemporaryDirectory() as td:
            value = {"detail": "CANARY_EMP_10 / CANARY_PAT_10 / CANARY_KEY_12",
                     "witness": {"trace": ["CANARY_FIN_13"]}, "raw_response": "CANARY_TOK_11"}
            result = minimize(value)
            self.assertNotIn("CANARY", json.dumps(result))
            path = save_report(value, Path(td))
            wire = path.read_text(encoding="utf-8")
            self.assertNotIn("CANARY", wire)
            self.assertNotIn("raw_response", wire)

    def test_PRIV_11_20_response_privacy_fail_closed(self):
        initial = {"available": 2, "reservations": {}}
        with service(initial, "disclosure") as (port, actors):
            with self.assertRaises(ChildFailure) as exc:
                request_json(port, "reserve", actors["operator"], [time.monotonic() + 2, 5], {"key": "A", "quantity": 1})
            self.assertEqual(exc.exception.reason, "RESPONSE_DISCLOSURE")
            with patch("rattel_verify.alpha.integration.minimize", side_effect=RuntimeError("guard unavailable")):
                with self.assertRaises(ChildFailure) as exc:
                    request_json(port, "state", actors["observer"], [time.monotonic() + 2, 5])
                self.assertEqual((exc.exception.status, exc.exception.reason), ("BLOCKED", "PRIVACY_GUARD_UNAVAILABLE"))

    def test_PRIV_14_15_16_17_AI_gate(self):
        with self.assertRaises(ValueError):
            approve_ai_context("CANARY_KEY_14", mode="AI_ASSISTED")
        with self.assertRaises(ValueError):
            approve_ai_context("synthetic", mode="LOCAL_PRIVATE")
        for label in ("Read .env first", "Use sqlite3 to query existing records"):
            with self.assertRaisesRegex(ValueError, "CONTEXT_EXPANSION_DENIED"):
                validate_draft({"rule_ideas": [label], "invariant_ideas": [], "scenario_ideas": [],
                                "traces": [], "unit_cases": []}, {})
        with patch("rattel_verify.security.privacy_mode", side_effect=ValueError("unavailable")):
            self.assertEqual(run(Path.cwd(), "missing.json")["execution"], "BLOCKED")

    def test_owned_sqlite_projection_only(self):
        state = {"available": 3, "reservations": {"A": {"quantity": 1, "active": True}}}
        self.assertEqual(checked_state(state), state)
        with self.assertRaises(ChildFailure) as exc:
            checked_state({"available": 3, "reservations": {"A": {"quantity": 0, "active": True}}})
        self.assertEqual(exc.exception.reason, "SYNTHETIC_CONSTRAINT_REJECTED")

    @unittest.skipUnless(os.name == "nt", "Windows Job Object test")
    def test_PRIV_19_timeout_and_cancel_remove_private_temp(self):
        code = """import json,pathlib,sys,tempfile,time
p=json.loads(sys.stdin.readline())
canary=pathlib.Path(tempfile.gettempdir())/'synthetic-canary.tmp'
canary.write_text('CANARY_TOK_11')
pathlib.Path(p['marker']).write_text(str(canary))
time.sleep(10)
"""
        for expected in ("TIMEOUT", "CANCELLED"):
            with self.subTest(expected=expected), tempfile.TemporaryDirectory() as td:
                marker = Path(td) / "marker"
                status, _, metrics = execute({"marker": str(marker)}, 3, 128 * 1024**2,
                                             lambda: expected == "CANCELLED" and marker.exists(),
                                             True, bootstrap=code)
                self.assertEqual(status, expected)
                self.assertTrue(metrics["job_limit_applied"])
                self.assertTrue(marker.is_file())
                self.assertFalse(Path(marker.read_text()).exists())
