"""INTERNAL_REGRESSION_TEST. Local acceptance fixtures, independent of Anti's corpus."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rattel_verify.contracts import verify_source_contracts_ast
from rattel_verify.fuzzer import fuzz_project
from rattel_verify.pbt_runner import run_pbt_file
from rattel_verify.project_runner import inspect_project
from rattel_verify.smt_prover import prove_source_smt


class InternalAuditRegression(unittest.TestCase):
    def test_universal_domain_and_static_blocklist(self):
        source = ("@contract(requires=lambda x: True, ensures=lambda result,x:result==x,"
                  " forbids=('network',))\ndef ident(x:int)->int: return x")
        ast_report = verify_source_contracts_ast(source)
        self.assertEqual(ast_report["violations"], [])
        self.assertEqual(ast_report["functions"][0]["capability_proofs"]["network"], "NO_PATTERN_DETECTED")
        proof = prove_source_smt(source)
        self.assertEqual(proof["functions"][0]["status"], "PROVEN_ALL_X")
        self.assertNotIn("network", proof["functions"][0]["verified_properties"])

    def test_empty_fuzz_and_pbt(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"RATTEL_TRUSTED_PROJECT": tmp}):
            path = Path(tmp) / "empty.py"
            path.write_text("x = 1")
            self.assertFalse(fuzz_project(tmp)["passed"])
            self.assertFalse(run_pbt_file(path)["passed"])

    def test_trust_and_async_contract_with_real_test(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tests").mkdir()
            (root / "tests/test_one.py").write_text(
                "import unittest\nclass TestOne(unittest.TestCase):\n"
                " def test_one(self): self.assertEqual(1 + 1, 2)")
            (root / "example.py").write_text(
                "@contract(ensures=lambda result:result)\nasync def ident(x:int)->int: return x")
            with patch.dict("os.environ", {"RATTEL_TRUSTED_PROJECT": ""}):
                with patch("rattel_verify.project_runner._run_plan", side_effect=AssertionError("executed")):
                    report = inspect_project(root, persist_history=False)
                self.assertEqual(report["quality_gate"], "INCOMPLETE")
                self.assertFalse(report["passed"])
                with self.assertRaises(PermissionError):
                    fuzz_project(root)
            with patch.dict("os.environ", {"RATTEL_TRUSTED_PROJECT": tmp}):
                report = inspect_project(root, persist_history=False)
                self.assertEqual(report["test_status"], "PASS")
                self.assertEqual(report["smt"]["functions"][0]["status"], "UNSUPPORTED")
                self.assertEqual(report["quality_gate"], "INCOMPLETE")
                self.assertFalse(report["passed"])
