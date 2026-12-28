import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rattel_verify.contracts import contract, ContractViolationError, verify_source_contracts_ast
from rattel_verify.project_runner import _run_plan, inspect_project


class InternalP0(unittest.TestCase):
    def test_predicate(self):
        src = "@contract(requires=42)\ndef f(): return 1"
        self.assertFalse(verify_source_contracts_ast(src)["passed"])

    def test_unrestricted(self):
        @contract(requires=True)
        def identity(x):
            return x
        self.assertEqual(identity(-2), -2)

    def test_mkdir(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "unused"
            create = contract(forbids=("filesystem_write",))(target.mkdir)
            with self.assertRaises(ContractViolationError):
                create()
            self.assertFalse(target.exists())

    def test_runner_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan = dict(name="local", cwd=tmp, cmd=[sys.executable, "-I", "-c", "import time; time.sleep(2)"])
            self.assertEqual(_run_plan(plan, timeout_s=.1)["kind"], "timeout")

    def test_project_timeout(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"RATTEL_TRUSTED_PROJECT":tmp}):
            (Path(tmp)/"app.py").write_text("x=1")
            with patch("rattel_verify.project_runner._detect_test_plans", return_value=[{"name":"local"}]), patch(
                "rattel_verify.project_runner._run_plan", return_value=dict(kind="timeout",scope="command",file="",title="local",detail="timeout")
            ):
                report = inspect_project(tmp, persist_history=False)
            self.assertEqual(report["test_status"], "TIMEOUT")
            self.assertEqual(report["quality_gate"], "INCOMPLETE")
            self.assertFalse(report["passed"])

    def test_import_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            for code, reason in [("import missing_fixture_dependency", "DEPENDENCY_MISSING"),
                                 ("raise ImportError('fixture')", "APPLICATION_IMPORT_ERROR"),
                                 ("raise ValueError('fixture')", "EXECUTION_FAILURE")]:
                plan = dict(name="fixture", cwd=tmp, cmd=[sys.executable, "-I", "-c", code])
                item = _run_plan(plan)
                self.assertEqual((item["kind"], item["reason"]), ("fail", reason))

    def test_timeout_tree(self):
        from rattel_verify import governor
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            pid = Path(tmp) / "child"
            script = ("import sys,time,subprocess,pathlib;"
                      "child=subprocess.Popen([sys.executable,'-I','-c','import time; time.sleep(10)']);"
                      "pathlib.Path('child').write_text(str(child.pid));time.sleep(10)")
            token = governor.active.set(governor.Budget(task_seconds=1))
            try:
                with self.assertRaisesRegex(governor.BudgetExceeded, "TASK_TIMEOUT"):
                    governor.run([sys.executable, "-I", "-c", script], cwd=tmp)
                self.assertFalse(governor.psutil.pid_exists(int(pid.read_text())))
            finally:
                governor.active.reset(token)
