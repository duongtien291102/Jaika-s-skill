"""Targeted privacy closure controls. All inputs and monitored outputs are synthetic."""
import hashlib
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from rattel_verify import governor
from rattel_verify.alpha.core import run
from rattel_verify.alpha.runner import execute
from rattel_verify.alpha.schema import read_input
from rattel_verify.history import save_report
from rattel_verify.project_runner import _run_plan
from rattel_verify.security import read_approved_ai_source, safe_replay_payload
from rattel_verify.trust import ISOLATION_REQUIRED
from test_alpha2_core import fixture


def pin(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class TargetedClosure(unittest.TestCase):
    def test_approved_file_context_detects_content_and_blocks_expansion(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "sample.py"
            source.write_bytes(b"def calc(): return 1\n")
            neighbor = root / "neighbor.py"
            neighbor.write_text("CANARY_KEY_14", encoding="utf-8")
            grant = {"root": str(root.resolve()), "files": {"sample.py": hashlib.sha256(source.read_bytes()).hexdigest()}}
            with patch.dict(os.environ, {"RATTEL_PRIVACY_MODE": "AI_ASSISTED", "RATTEL_AI_FILE_SCOPE": json.dumps(grant),
                                         "RATTEL_APPROVED_AI_CONTEXTS": pin(grant)}):
                self.assertEqual(read_approved_ai_source(root, "sample.py"), "def calc(): return 1\n")
                with patch.object(Path, "open", side_effect=AssertionError("unauthorized input read")):
                    with self.assertRaisesRegex(ValueError, "CONTEXT_EXPANSION_DENIED"):
                        read_approved_ai_source(root, "neighbor.py")
                    with self.assertRaisesRegex(ValueError, "CONTEXT_EXPANSION_DENIED"):
                        read_approved_ai_source(root, "../outside.py")
                source.write_bytes(b"def calc(): return 2\n")
                with self.assertRaisesRegex(ValueError, "CONTEXT_EXPANSION_DENIED"):
                    read_approved_ai_source(root, "sample.py")

    def test_legacy_plan_blocked_before_process_creation(self):
        with patch("rattel_verify.governor.run", side_effect=AssertionError("unexpected execution")):
            result = _run_plan({"name": "synthetic program", "cmd": ["placeholder"], "cwd": "."})
        self.assertEqual(result["reason"], ISOLATION_REQUIRED)
        self.assertEqual(result["kind"], "skip")

    def test_arbitrary_callable_blocked_before_worker_creation_and_no_fallback(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.dict(os.environ, fixture(root)), patch(
                "rattel_verify.alpha.adapters.FoundationAdapter.execute", side_effect=AssertionError("unexpected execution")
            ):
                report = run(root, "registry.json")
            self.assertEqual(report["gate"], "INCOMPLETE")
            self.assertEqual(report["rows"][0]["reason"], ISOLATION_REQUIRED)

    def test_positive_detector_then_history_and_replay_privacy(self):
        marker = "CANARY_" + "FIN_13"
        data = {"trace": [{"args": {"reference": marker}}], "raw-response": marker}
        self.assertIn(marker, json.dumps(data))
        self.assertFalse(safe_replay_payload(data))
        self.assertTrue(safe_replay_payload({"trace": [{"args": {"reference": 4}}]}))
        with tempfile.TemporaryDirectory() as td:
            history = save_report(data, Path(td)).read_text(encoding="utf-8")
        self.assertNotIn(marker, history)
        self.assertNotIn("raw-response", history)

    def test_governor_uses_bounded_in_memory_protocol_not_spool(self):
        token = governor.active.set(governor.Budget(output_bytes=4096))
        try:
            with patch("tempfile.TemporaryFile", side_effect=AssertionError("raw spool must not open")):
                proc = governor.run([sys.executable, "-I", "-c",
                    "import sys; print('synthetic-stdout'); print('synthetic-stderr',file=sys.stderr)"],
                    text=True, capture_output=True, timeout=5)
                self.assertIn("synthetic-stdout", proc.stdout)
                self.assertIn("synthetic-stderr", proc.stderr)
                with self.assertRaisesRegex(governor.BudgetExceeded, "OUTPUT_BUDGET"):
                    governor.run([sys.executable, "-I", "-c","print('A'*20000)"], text=True, capture_output=True, timeout=5)
        finally:
            governor.active.reset(token)

    @unittest.skipUnless(os.name == "nt", "Windows Job Object and junction")
    def test_windows_junction_refused_and_worker_has_no_raw_spool(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            allowed, private = base / "allowed", base / "fixture-only"
            allowed.mkdir()
            private.mkdir()
            (private / "target.py").write_text("synthetic only", encoding="utf-8")
            env = dict(os.environ, RATTEL_CASE_JUNCTION=str(allowed / "alias"), RATTEL_CASE_TARGET=str(private))
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                            "New-Item -ItemType Junction -Path $env:RATTEL_CASE_JUNCTION -Target $env:RATTEL_CASE_TARGET | Out-Null"],
                           check=True, env=env, capture_output=True, timeout=10)
            with self.assertRaisesRegex(ValueError, "LINKED_INPUT"):
                read_input(allowed, "alias/target.py")
            with patch("tempfile.TemporaryFile", side_effect=AssertionError("raw spool must not open")):
                for expected in ("COMPLETE", "CANCELLED", "TIMEOUT"):
                    marker = base / expected
                    code = ("import json,sys,time,pathlib; p=json.loads(sys.stdin.readline()); "
                            "pathlib.Path(p['marker']).touch(); print('{}',flush=True); time.sleep(p['delay'])")
                    status, _, stats = execute({"marker": str(marker), "delay": 0 if expected == "COMPLETE" else 10},
                        1.3, 128 * 1024**2, lambda: expected == "CANCELLED" and marker.exists(), True, bootstrap=code)
                    self.assertEqual(status, expected)
                    self.assertTrue(stats["job_limit_applied"])
