import sys
import tempfile
from unittest.mock import patch
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rattel_verify.contracts import verify_source_contracts_ast  # noqa: E402
from rattel_verify.project_runner import inspect_project  # noqa: E402


class TestProofIntegrityAndAntiTrivialPass(unittest.TestCase):
    def test_trivial_contract_lambda_true_fails(self) -> None:
        src = (
            "from rattel_verify import contract\n"
            "@contract(ensures=[lambda result: True])\n"
            "def dummy(x: int) -> int:\n"
            "    return x\n"
        )
        res = verify_source_contracts_ast(src, filename="dummy.py")
        self.assertFalse(res["passed"])
        self.assertIn("trivial_contract_predicate", {v["rule"] for v in res["violations"]})

    def test_trivial_contract_tuple_predicate_fails(self) -> None:
        src = (
            "from rattel_verify import contract\n"
            "@contract(ensures=(lambda result: True, 'always ok'))\n"
            "def dummy2(x: int) -> int:\n"
            "    return x\n"
        )
        res = verify_source_contracts_ast(src, filename="dummy2.py")
        self.assertFalse(res["passed"])
        self.assertIn("trivial_contract_predicate", {v["rule"] for v in res["violations"]})

    def test_integrity_warnings_detect_bypasses_and_ignore_typed_except(self) -> None:
        src = (
            "import unittest\n"
            "def f():\n"
            "    try:\n"
            "        return 1\n"
            "    except OSError:\n"
            "        pass\n"
            "    try:\n"
            "        return 2\n"
            "    except:\n"
            "        pass\n"
            "    assert True\n"
            "class T(unittest.TestCase):\n"
            "    @unittest.skip('later')\n"
            "    def test_skip(self):\n"
            "        pass\n"
        )
        res = verify_source_contracts_ast(src, filename="bypasses.py")
        self.assertTrue(res["passed"])
        rules = [w["rule"] for w in res["integrity_warnings"]]
        self.assertIn("trivial_assert", rules)
        self.assertIn("skipped_test", rules)
        self.assertEqual(rules.count("bare_except_pass"), 1)

    def test_inspect_project_flags_trivial_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"RATTEL_TRUSTED_PROJECT": tmp}):
            root = Path(tmp)
            (root / "app.py").write_text("x = 1\n", encoding="utf-8")
            rep = inspect_project(root, run_tests=True, run_fuzz=False, persist_history=False)
            self.assertFalse(rep["passed"])
            self.assertTrue(rep["trivial_pass"])
            self.assertEqual(rep["verification_level"], "INCOMPLETE")
            self.assertTrue(any("Trivial PASS" in w for w in rep["coverage_warnings"]))

    def test_inspect_project_reports_strong_pass_when_all_layers_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"RATTEL_TRUSTED_PROJECT": tmp}):
            root = Path(tmp)
            (root / "math_mod.py").write_text(
                "def add_one(x: int) -> int:\n"
                "    return x + 1\n"
                "def _mark():\n"
                "    pass\n",
                encoding="utf-8",
            )
            # Add a real @contract using a local no-op decorator so the temp project runs cleanly without imports.
            (root / "math_mod.py").write_text(
                "def contract(**kwargs):\n"
                "    return lambda fn: fn\n"
                "@contract(ensures=[lambda result, x: result == x + 1])\n"
                "def add_one(x: int) -> int:\n"
                "    return x + 1\n",
                encoding="utf-8",
            )
            tests_dir = root / "tests"
            tests_dir.mkdir()
            (tests_dir / "test_math.py").write_text(
                "import unittest\n"
                "from math_mod import add_one\n"
                "class T(unittest.TestCase):\n"
                "    def test_add_one(self):\n"
                "        self.assertEqual(add_one(2), 3)\n",
                encoding="utf-8",
            )
            rep = inspect_project(root, run_tests=True, run_fuzz=True, fuzz_cases=5, persist_history=False)
            self.assertTrue(rep["passed"])
            self.assertFalse(rep["trivial_pass"])
            self.assertEqual(rep["verification_level"], "PASS_STRONG")
            self.assertEqual(rep["coverage_warnings"], [])
            self.assertTrue(rep["coverage"]["fuzz_ran"])


if __name__ == "__main__":
    unittest.main()
