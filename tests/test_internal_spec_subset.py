import tempfile,unittest
from pathlib import Path
from rattel_verify.project_runner import inspect_project
from rattel_verify.spec_checks import evaluate


class SpecSubset(unittest.TestCase):
    def test_spec_subset(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            source = root / "app.py"
            source.write_text("def add(x:int): return x+1")
            report = inspect_project(root, persist_history=False, run_tests=False)
            for expr, status in [("result==x+1","PROVEN"), ("result==999999","VIOLATED"),
                                 ("result==result","SPEC_OBLIGATIONS_NOT_EVALUATED"),
                                 ("foo(result)","SPEC_OBLIGATIONS_NOT_EVALUATED")]:
                spec = dict(ensures=[dict(target="add",expr=expr)])
                self.assertEqual(evaluate(root,spec,report)["status"],status)
            source.write_text("def add(x:int): return x-1")
            self.assertEqual(evaluate(root,spec,report)["evaluated_count"],0)
            self.assertEqual(report["incomplete_reason"],"STALE_SOURCE")
