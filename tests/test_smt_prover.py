import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rattel_verify.smt_prover import is_z3_available, prove_source_smt  # noqa: E402


@unittest.skipUnless(is_z3_available(), "optional z3-solver")
class TestRattleMiniSMTProver(unittest.TestCase):
    def test_z3_is_available(self) -> None:
        self.assertTrue(is_z3_available())

    def test_proves_safe_wallet_deposit_and_transfer_for_all_inputs(self) -> None:
        src = (
            "from rattel_verify import contract\n"
            "@contract(\n"
            "    requires=[lambda balance, amount: balance >= 0 and amount > 0],\n"
            "    ensures=[lambda result, balance, amount: result == balance + amount and result > balance],\n"
            ")\n"
            "def deposit(balance: int, amount: int) -> int:\n"
            "    return balance + amount\n"
            "@contract(\n"
            "    requires=[lambda sender, receiver, amount: sender >= amount and amount > 0 and receiver >= 0],\n"
            "    ensures=[lambda result, sender, receiver: result[0] + result[1] == sender + receiver and result[0] >= 0],\n"
            ")\n"
            "def transfer(sender: int, receiver: int, amount: int) -> tuple[int, int]:\n"
            "    return sender - amount, receiver + amount\n"
        )
        rep = prove_source_smt(src, filename="wallet.py")
        self.assertTrue(rep["available"])
        self.assertEqual(rep["proven_count"], 2)
        self.assertEqual(rep["counterexample_count"], 0)
        for fn in rep["functions"]:
            self.assertEqual(fn["status"], "PROVEN_ALL_X")

    def test_finds_counterexample_in_broken_discount(self) -> None:
        src = (
            "from rattel_verify import contract\n"
            "@contract(\n"
            "    requires=[lambda price, percent: price >= 0 and percent >= 0],\n"
            "    ensures=[lambda result, price: 0 <= result <= price],\n"
            ")\n"
            "def apply_discount(price: int, percent: int) -> int:\n"
            "    return price * (100 - percent) // 100\n"
        )
        rep = prove_source_smt(src, filename="discount.py")
        self.assertEqual(rep["counterexample_count"], 1)
        fn = rep["functions"][0]
        self.assertEqual(fn["status"], "COUNTEREXAMPLE")
        self.assertIsNotNone(fn["counterexample"])

    def test_proves_fixed_discount_with_branching_clamp(self) -> None:
        src = (
            "from rattel_verify import contract\n"
            "@contract(\n"
            "    requires=[lambda price, percent: price >= 0 and percent >= 0],\n"
            "    ensures=[lambda result, price: 0 <= result <= price],\n"
            ")\n"
            "def apply_discount(price: int, percent: int) -> int:\n"
            "    if percent >= 100:\n"
            "        return 0\n"
            "    return price * (100 - percent) // 100\n"
        )
        rep = prove_source_smt(src, filename="discount_fixed.py")
        self.assertEqual(rep["proven_count"], 1)
        self.assertEqual(rep["functions"][0]["status"], "PROVEN_ALL_X")

    def test_detects_possible_division_by_zero(self) -> None:
        src = (
            "from rattel_verify import contract\n"
            "@contract(\n"
            "    requires=[lambda a, b: a >= 0],\n"
            "    ensures=[lambda result: result >= 0],\n"
            ")\n"
            "def ratio(a: int, b: int) -> int:\n"
            "    return a // b\n"
        )
        rep = prove_source_smt(src, filename="ratio.py")
        fn = rep["functions"][0]
        self.assertEqual(fn["status"], "COUNTEREXAMPLE")
        self.assertIn("division by zero", fn["detail"])
        self.assertEqual(fn["counterexample"]["b"], "0")

    def test_unsupported_loop_fails_closed(self) -> None:
        src = (
            "from rattel_verify import contract\n"
            "@contract(\n"
            "    requires=[lambda n: n >= 0],\n"
            "    ensures=[lambda result: result >= 0],\n"
            ")\n"
            "def sum_to(n: int) -> int:\n"
            "    total = 0\n"
            "    while n > 0:\n"
            "        total = total + n\n"
            "        n = n - 1\n"
            "    return total\n"
        )
        rep = prove_source_smt(src, filename="loop.py")
        self.assertEqual(rep["proven_count"], 0)
        self.assertEqual(rep["functions"][0]["status"], "UNSUPPORTED")

    def test_verify_snippet_api_includes_smt_report(self) -> None:
        import json
        import threading
        import urllib.request
        from rattel_verify.server import create_server

        server = create_server(host="127.0.0.1", port=0, workspace_root=ROOT)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            broken_src = (
                "from rattel_verify import contract\n"
                "@contract(\n"
                "    requires=[lambda price, percent: price >= 0 and percent >= 0],\n"
                "    ensures=[lambda result, price: 0 <= result <= price],\n"
                ")\n"
                "def apply_discount(price: int, percent: int) -> int:\n"
                "    return price * (100 - percent) // 100\n"
            )
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/verify-snippet",
                data=json.dumps({"source": broken_src}).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-Requested-With": "fetch"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                self.assertFalse(body["passed"])
                self.assertTrue(body["smt"]["available"])
                self.assertEqual(body["smt"]["counterexample_count"], 1)
                self.assertEqual(body["smt"]["functions"][0]["status"], "COUNTEREXAMPLE")
        finally:
            server.shutdown()
            server.server_close()

    def test_float_returns_unsupported(self) -> None:
        src = (
            "from rattel_verify import contract\n"
            "@contract(ensures=[lambda result: result])\n"
            "def f(x: float) -> bool:\n"
            "    return x + 1.0 > x\n"
        )
        rep = prove_source_smt(src, filename="t.py")
        fn = rep["functions"][0]
        self.assertEqual(fn["status"], "UNSUPPORTED")
        self.assertEqual(fn["detail"], "float_semantics")
        self.assertIsNone(fn["counterexample"])

    def test_float_1e20_not_proven(self) -> None:
        src = (
            "from rattel_verify import contract\n"
            "@contract(ensures=[lambda result, x: result > x])\n"
            "def f(x: float) -> float:\n"
            "    return x + 1.0\n"
        )
        rep = prove_source_smt(src, filename="t.py")
        fn = rep["functions"][0]
        self.assertEqual(fn["status"], "UNSUPPORTED")
        self.assertEqual(fn["detail"], "float_semantics")

    def test_mixed_int_and_float_in_same_source(self) -> None:
        src = (
            "from rattel_verify import contract\n"
            "@contract(requires=[lambda x: x >= 0], ensures=[lambda result, x: result > x])\n"
            "def inc_int(x: int) -> int:\n"
            "    return x + 1\n"
            "@contract(ensures=[lambda result, x: result > x])\n"
            "def inc_float(x: float) -> float:\n"
            "    return x + 1.0\n"
        )
        rep = prove_source_smt(src, filename="mixed.py")
        by_name = {fn["function"]: fn for fn in rep["functions"]}
        self.assertEqual(by_name["inc_int"]["status"], "PROVEN_ALL_X")
        self.assertEqual(by_name["inc_float"]["status"], "UNSUPPORTED")
        self.assertEqual(by_name["inc_float"]["detail"], "float_semantics")

    def test_trivial_both_unsupported(self) -> None:
        src = (
            "from rattel_verify import contract\n"
            "@contract(requires=[lambda x: True], ensures=[lambda result: True])\n"
            "def f(x: int) -> int:\n"
            "    return x\n"
        )
        rep = prove_source_smt(src, filename="t.py")
        self.assertEqual(rep["functions"][0]["status"], "UNSUPPORTED")
        self.assertEqual(rep["functions"][0]["detail"], "trivial_contract")

    def test_trivial_ensures_only(self) -> None:
        src = (
            "from rattel_verify import contract\n"
            "@contract(requires=[lambda x: x > 0], ensures=[lambda result: True])\n"
            "def f(x: int) -> int:\n"
            "    return x\n"
        )
        rep = prove_source_smt(src, filename="t.py")
        self.assertEqual(rep["functions"][0]["status"], "UNSUPPORTED")
        self.assertEqual(rep["functions"][0]["detail"], "trivial_ensures")

    def test_trivial_requires_true_only_is_ok(self) -> None:
        src = (
            "from rattel_verify import contract\n"
            "@contract(requires=[lambda x: True], ensures=[lambda result: result >= 0])\n"
            "def f(x: int) -> int:\n"
            "    return x * x\n"
        )
        rep = prove_source_smt(src, filename="t.py")
        self.assertIn(rep["functions"][0]["status"], ("PROVEN_ALL_X", "COUNTEREXAMPLE"))

    def test_trivial_requires_false(self) -> None:
        src = (
            "from rattel_verify import contract\n"
            "@contract(requires=[lambda x: False], ensures=[lambda result: result > 0])\n"
            "def f(x: int) -> int:\n"
            "    return x\n"
        )
        rep = prove_source_smt(src, filename="t.py")
        self.assertEqual(rep["functions"][0]["status"], "UNSUPPORTED")
        self.assertEqual(rep["functions"][0]["detail"], "trivial_requires_false")

    def test_non_trivial_still_runs(self) -> None:
        src = (
            "from rattel_verify import contract\n"
            "@contract(requires=[lambda x: x > 0], ensures=[lambda result: result > 0])\n"
            "def f(x: int) -> int:\n"
            "    return x + 1\n"
        )
        rep = prove_source_smt(src, filename="t.py")
        self.assertEqual(rep["functions"][0]["status"], "PROVEN_ALL_X")


if __name__ == "__main__":
    unittest.main()
