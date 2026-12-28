import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rattel_verify import history, smt_prover
from rattel_verify.project_runner import inspect_project


class CandidateTests(unittest.TestCase):
    def test_module_effects(self):
        f = "@contract(ensures=lambda result: result>=0)\ndef f(x:int): return abs(x)"
        for prefix in ("import builtins\nbuiltins.abs = int", "configure()", "import other", "class Config: pass"):
            with self.subTest(prefix=prefix):
                self.assertEqual(smt_prover.prove_source_smt(prefix+"\n"+f)["functions"][0]["status"], "UNSUPPORTED")

    def test_separate_status_and_manifest(self):
        with tempfile.TemporaryDirectory() as td, patch.dict(os.environ,{"RATTEL_TRUSTED_PROJECT":td}):
            root=Path(td)
            db=root/"history"
            (root/"tests").mkdir()
            test=root/"tests/test_x.py"
            test.write_text("import unittest\nclass T(unittest.TestCase):\n def test_ok(self):self.assertEqual(1+1,2)")
            source=root/"calc.py"
            source.write_text("@contract(ensures=lambda result,x:result==x+1)\ndef f(x:int):return x")
            report=inspect_project(root,history_dir=db)
            self.assertEqual((report["test_status"],report["smt"]["status"],report["quality_gate"]),("PASS","COUNTEREXAMPLE","FAIL"))
            self.assertIn("tests/test_x.py",report["evidence"]["file_sha256"])
            self.assertIn("calc.py",report["evidence"]["file_sha256"])
            self.assertEqual(history.evidence_state(report),"CURRENT")
            for p in [test,source]:
                original=p.read_bytes()
                p.write_bytes(original+b"\n")
                self.assertEqual(history.evidence_state(report),"STALE")
                p.write_bytes(original)
            self.assertIn("Solver",next(it["detail"] for it in report["items"] if it["scope"]=="z3"))
