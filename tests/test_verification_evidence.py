import ast
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from rattel_verify import evidence, governor, smt_prover as smt
from rattel_verify.witness import replay


@unittest.skipUnless(smt.is_z3_available(), "Z3 optional")
class ProofEvidenceTests(unittest.TestCase):
    def test_branching_reassignment_matches_runtime(self):
        body = """def f(x:int, y:int):
    x = x - y
    if x < 0:
        if y == 0:
            return -x
        return x // y
    return x % y if y != 0 else x
"""
        namespace = {}
        exec(body, namespace)
        node = ast.parse(body).body[0]
        for x in range(-5,6):
            for y in range(-5,6):
                with self.subTest(x=x,y=y):
                    checks = []
                    result = smt._exec_stmts(node.body, dict(x=smt.z3.IntVal(x), y=smt.z3.IntVal(y)), checks)
                    self.assertTrue(all(smt.z3.is_true(smt.z3.simplify(c)) for c,_ in checks))
                    self.assertEqual(smt.z3.simplify(result).as_long(),namespace["f"](x,y))

    def test_replay_scope_mutation_mismatch(self):
        source = "@contract(ensures=lambda result: result >= 0)\ndef f(x:int): return x"
        fn = smt.prove_source_smt(source, trusted_replay=True)["functions"][0]
        self.assertEqual(fn["replay"]["status"],"CONFIRMED")
        self.assertTrue(fn["contract_hash"] and fn["source_hash"])
        self.assertEqual(fn["solver_result"],"sat")
        self.assertEqual(fn["adequacy"]["weakness_classification"],"heuristic")
        node = ast.parse(source).body[0]
        fn["counterexample"]["result"] = "456"
        self.assertEqual(replay(source,node,fn,trusted=True)["status"],"MODEL_MISMATCH")
        self.assertEqual(replay(source,node,fn)["status"],"REPLAY_UNAVAILABLE")

    def test_exception_and_unsupported(self):
        for body,status in [("return 1 // x","COUNTEREXAMPLE"),("raise ValueError()","UNSUPPORTED"),
                            ("return x\n    raise ValueError()","UNSUPPORTED")]:
            src = "@contract(ensures=lambda result: result > 0)\ndef f(x:int):\n    "+body
            fn=smt.prove_source_smt(src,trusted_replay=True)["functions"][0]
            self.assertEqual(fn["status"],status)
            if status=="COUNTEREXAMPLE":
                self.assertEqual(fn["replay"]["runtime"]["exception"],"ZeroDivisionError")

    def test_vacuous_domain_and_tautology(self):
        for contract,reason in [("requires=lambda x:x>3 and x<1, ensures=lambda result:result>0","unsatisfiable_precondition"),
                                ("ensures=lambda result:result>3 or result<=3","tautological_postcondition")]:
            fn=smt.prove_source_smt(f"@contract({contract})\ndef f(x:int): return x")["functions"][0]
            self.assertEqual(fn["detail"],reason)
            self.assertEqual(fn["status"],"UNSUPPORTED")


class BudgetTests(unittest.TestCase):
    def test_timeout_memory_and_output(self):
        for opt,reason in [(dict(task_seconds=.15),"TASK_TIMEOUT"),(dict(output_bytes=100),"OUTPUT_BUDGET")]:
            token=governor.active.set(governor.Budget(**opt))
            try:
                with self.assertRaisesRegex(governor.BudgetExceeded,reason):
                    governor.run([sys.executable,"-c","import time;print('x'*200,flush=True);time.sleep(3)"])
            finally:
                governor.active.reset(token)

    @unittest.skipUnless(governor.psutil,"psutil optional")
    def test_memory(self):
        token=governor.active.set(governor.Budget(memory_mb=1))
        try:
            with self.assertRaisesRegex(governor.BudgetExceeded,"MEMORY"):
                governor.run([sys.executable,"-c","import time;time.sleep(5)"])
        finally:
            governor.active.reset(token)

    @unittest.skipUnless(governor.psutil,"psutil optional")
    def test_cancel_cleans_grandchild(self):
        with tempfile.TemporaryDirectory() as tmp:
            pid=Path(tmp)/"pid"
            script=("import subprocess,sys,time,pathlib;"
                    "p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(30)']);"
                    f"pathlib.Path({str(pid)!r}).write_text(str(p.pid));time.sleep(30)")
            token=governor.active.set(governor.Budget(cancel=pid.exists))
            try:
                with self.assertRaisesRegex(governor.BudgetExceeded,"CANCELLED"):
                    governor.run([sys.executable,"-c",script])
                self.assertFalse(governor.psutil.pid_exists(int(pid.read_text())))
            finally:
                governor.active.reset(token)

    def test_fingerprint_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            p=root/"f.py"
            p.write_text("x=1")
            before=evidence.snapshot(root,["f.py"])
            p.write_text("x=2")
            self.assertNotEqual(before,evidence.snapshot(root,["f.py"]))
