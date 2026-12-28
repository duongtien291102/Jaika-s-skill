"""Differential regression corpus for the supported Python integer semantics."""
import ast
import unittest
from unittest.mock import patch

from rattel_verify import smt_prover as smt


class AvailabilityTests(unittest.TestCase):
    def test_missing_solver_preserves_unverified_function(self):
        with patch.object(smt, "_Z3_AVAILABLE", False):
            report = smt.prove_source_smt("@contract(ensures=lambda result: result > 0)\ndef f() -> int: return 1")
        self.assertFalse(report["available"])
        self.assertEqual(report["functions"][0]["status"], "UNVERIFIED")


@unittest.skipUnless(smt.is_z3_available(), "optional z3-solver")
class DifferentialTests(unittest.TestCase):
    def test_float_rounding_and_float_producing_operations(self):
        self.assertFalse(1e20 + 1.0 > 1e20)
        for annotation, expr in [("float", "x + 1.0"), ("int", "x + 1.0"), ("int", "x / 2")]:
            source = f"@contract(ensures=lambda result,x: result > x)\ndef f(x:{annotation}): return {expr}"
            self.assertEqual(smt.prove_source_smt(source)["functions"][0]["status"], "UNSUPPORTED")

    def test_against_python(self):
        z3 = smt.z3
        values = (-7, -3, -1, 0, 1, 3, 7)
        expressions = ("a // b", "a % b", "a // b if b else 0",
                       "b != 0 and a // b > 1", "b == 0 or a % b == 1",
                       "b != 0 != a // b")
        for expr in expressions:
            # The supported ternary requires an explicitly Boolean condition.
            expr = expr.replace("if b else", "if b != 0 else")
            tree = ast.parse(expr, mode="eval").body
            for a in values:
                for b in values:
                    with self.subTest(expr=expr, a=a, b=b):
                        checks = []
                        value = smt._eval_expr(tree, dict(a=z3.IntVal(a), b=z3.IntVal(b)), checks)
                        safe = all(z3.is_true(z3.simplify(c)) for c, _ in checks)
                        try:
                            expected = eval(expr, {"__builtins__": {}}, dict(a=a, b=b))
                        except ZeroDivisionError:
                            self.assertFalse(safe)
                        else:
                            self.assertTrue(safe)
                            actual = z3.simplify(value)
                            self.assertEqual(z3.is_true(actual) if type(expected) is bool else actual.as_long(), expected)

    def test_project_persists_mixed_results_and_witness(self):
        import tempfile
        from pathlib import Path
        from rattel_verify.project_runner import inspect_project
        from rattel_verify.history import list_reports, report_items

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sample.py").write_text(
                "@contract(ensures=lambda result: result >= 0)\ndef bad(x:int): return x\n"
                "@contract(ensures=lambda result: result >= 0)\ndef good(x:int): return abs(x)\n"
                "@contract(ensures=lambda result: result >= 0)\ndef floating(x:float): return x\n")
            history = root / ".reports"
            report = inspect_project(root, run_tests=False, history_dir=history)
            counts = report["smt"]["counts"]
            self.assertEqual((counts["COUNTEREXAMPLE"], counts["PROVEN_ALL_X"], counts["UNSUPPORTED"]), (1, 1, 1))
            self.assertEqual(list_reports(history)[0]["test_status"], "NOT_RUN")
            records = report_items(report["history_id"], history)
            witness = next(i for i in records if i["scope"] == "z3" and i["kind"] == "fail")
            self.assertIn("sample.py:2", witness["title"])
            self.assertIn('"x":', witness["detail"])
