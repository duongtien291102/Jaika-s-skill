import unittest
from unittest.mock import patch
from rattel_verify import smt_prover as smt, governor


class Delta(unittest.TestCase):
    def status(self, src):
        return smt.prove_source_smt(src)["functions"][0]["status"]

    def test_bindings(self):
        body = "@contract(ensures=lambda result:result>=0)\ndef f(x:int): return abs(x)"
        for prefix in ["async def abs(x): return x", "def abs(x): return x", "abs = int",
                       "from builtins import int as abs", "from builtins import *",
                       "try: pass\nexcept Exception as abs: pass", "del abs"]:
            with self.subTest(prefix=prefix):
                self.assertEqual(self.status(prefix+"\n"+body), "UNSUPPORTED")
        namespace = {}
        exec("async def abs(x): return x\ndef f(x): return abs(x)", namespace)
        coro = namespace["f"](-1)
        self.assertTrue(hasattr(coro, "__await__"))
        coro.close()

    def test_output(self):
        for result, pred in [("x","result <= result"), ("(x,x+1)", "result[0] <= result[0]"),
                             ("(x,x+1)", "result[1] > x or result[1] <= x")]:
            src = f"@contract(ensures=lambda result,x: {pred})\ndef f(x:int): return {result}"
            self.assertEqual(self.status(src), "UNSUPPORTED")
        self.assertEqual(self.status("@contract(ensures=lambda result,x: result[1]==x+1)\ndef f(x:int): return (x,x+1)"), "PROVEN_ALL_X")

    def test_monitor(self):
        with patch.object(governor, "psutil", None):
            stats = governor.Budget().stats()
            self.assertEqual(stats["ram_measurement"], "RESOURCE_MONITOR_UNAVAILABLE")
            self.assertIsNone(stats["peak_sampled_rss_bytes"])
        self.assertFalse(governor.Budget().stats()["hard_memory_limit"])
