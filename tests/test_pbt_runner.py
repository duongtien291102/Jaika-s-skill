import sys
import tempfile
from unittest.mock import patch
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rattel_verify.pbt_runner import is_hypothesis_available, run_pbt_file  # noqa: E402


@unittest.skipUnless(is_hypothesis_available(), "optional hypothesis")
class TestHypothesisPBTRunner(unittest.TestCase):
    def test_hypothesis_passes_safe_function(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"RATTEL_TRUSTED_PROJECT": tmp}):
            p = Path(tmp) / "safe.py"
            p.write_text("def double(x: int) -> int:\n    return x * 2\n", encoding="utf-8")
            rep = run_pbt_file(p, max_examples=30, seed=7)
            self.assertTrue(rep["available"])
            self.assertTrue(rep["passed"])
            self.assertEqual(rep["functions_tested"], 1)
            self.assertEqual(rep["counterexamples"], [])

    def test_hypothesis_finds_division_by_zero_counterexample(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"RATTEL_TRUSTED_PROJECT": tmp}):
            p = Path(tmp) / "div.py"
            p.write_text("def safe_div(a: int, b: int) -> float:\n    return a / b\n", encoding="utf-8")
            rep = run_pbt_file(p, max_examples=50, seed=1)
            self.assertFalse(rep["passed"])
            self.assertEqual(len(rep["counterexamples"]), 1)
            self.assertEqual(rep["counterexamples"][0]["function"], "safe_div")
            self.assertIn("ZeroDivision", rep["counterexamples"][0]["detail"])

    def test_hypothesis_detects_property_violation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"RATTEL_TRUSTED_PROJECT": tmp}):
            p = Path(tmp) / "prop.py"
            p.write_text("def inc(x: int) -> int:\n    return x + 1\n", encoding="utf-8")
            rep = run_pbt_file(p, max_examples=40, seed=3, properties={"inc": "res >= 0"})
            self.assertFalse(rep["passed"])
            self.assertEqual(rep["counterexamples"][0]["function"], "inc")


if __name__ == "__main__":
    unittest.main()
