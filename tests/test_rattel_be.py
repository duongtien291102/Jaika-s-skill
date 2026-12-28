import json
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rattel_verify.contracts import (  # noqa: E402
    ContractViolationError,
    check_contract_regression,
    contract,
    verify_source_contracts_ast,
)
from rattel_verify.server import create_server  # noqa: E402


class TestRattleContracts(unittest.TestCase):
    def test_valid_requires_and_ensures(self) -> None:
        @contract(
            requires=[lambda x, y: x >= 0 and y >= 0],
            ensures=[lambda result, x, y: result == x + y],
            forbids=("network", "subprocess", "filesystem_write", "eval"),
        )
        def add_non_neg(x: int, y: int) -> int:
            return x + y

        self.assertEqual(add_non_neg(3, 4), 7)

    def test_requires_violation_raises(self) -> None:
        @contract(requires=[lambda x: x > 0])
        def positive_only(x: int) -> int:
            return x

        with self.assertRaises(ContractViolationError):
            positive_only(-5)

    def test_ensures_violation_raises(self) -> None:
        @contract(ensures=[lambda result: result >= 0])
        def broken_abs(x: int) -> int:
            return x

        with self.assertRaises(ContractViolationError):
            broken_abs(-1)

    def test_runtime_forbids_blocks_filesystem_write_and_subprocess(self) -> None:
        # Delegate through undecorated helpers so this test exercises the runtime
        # audit hook (dynamic escape) while keeping the repository AST-clean.
        def _write_helper(path: Path) -> None:
            with open(path, "w", encoding="utf-8") as f:
                f.write("bad")

        def _proc_helper() -> None:
            subprocess.Popen([sys.executable, "-c", "pass"])

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "out.txt"

            @contract(forbids=("filesystem_write",))
            def sneaky_writer() -> None:
                _write_helper(target)

            with self.assertRaises(ContractViolationError):
                sneaky_writer()
            self.assertFalse(target.exists())

        @contract(forbids=("subprocess",))
        def sneaky_proc() -> None:
            _proc_helper()

        with self.assertRaises(ContractViolationError):
            sneaky_proc()

    def test_ast_prover_detects_forbidden_network_and_eval(self) -> None:
        bad_code = (
            "import socket\n"
            "@contract(forbids=('network', 'eval'))\n"
            "def bad(x):\n"
            "    s = socket.socket()\n"
            "    return eval(x)\n"
        )
        report = verify_source_contracts_ast(bad_code, filename="bad.py")
        self.assertFalse(report["passed"])
        caps = {v["capability"] for v in report["violations"]}
        self.assertEqual(caps, {"network", "eval"})
        proofs = report["functions"][0]["capability_proofs"]
        self.assertEqual(proofs["network"], "VIOLATION")
        self.assertEqual(proofs["subprocess"], "NOT_CONSTRAINED")

    def test_ast_prover_proves_safe_wallet(self) -> None:
        wallet_src = (ROOT / "examples" / "safe_wallet.py").read_text(encoding="utf-8")
        report = verify_source_contracts_ast(wallet_src, filename="safe_wallet.py")
        self.assertTrue(report["passed"])
        self.assertEqual(len(report["functions"]), 3)
        for fn in report["functions"]:
            self.assertEqual(fn["capability_proofs"]["network"], "NO_PATTERN_DETECTED")
            self.assertEqual(fn["capability_proofs"]["filesystem_write"], "NO_PATTERN_DETECTED")

    def test_contract_regression_detects_stripped_decorator(self) -> None:
        old_src = "@contract(requires=[lambda x: x > 0])\ndef f(x):\n    return x\n"
        new_src = "def f(x):\n    return x\n"
        regs = check_contract_regression(old_src, new_src)
        self.assertEqual(len(regs), 1)
        self.assertIn("f", regs[0])

    def test_stop_hook_contract(self) -> None:
        hook_script = ROOT / ".agents" / "scripts" / "rattel_hook.py"
        payload = {"terminationReason": "NO_TOOL_CALL", "continuationActive": False}
        proc = subprocess.run(
            [sys.executable, str(hook_script)],
            cwd=str(ROOT / ".agents"),
            input=json.dumps(payload),
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=True,
        )
        out = json.loads(proc.stdout)
        self.assertEqual(set(out.keys()), {"decision"})
        self.assertEqual(out["decision"], "stop")

    def test_http_api_endpoints(self) -> None:
        server = create_server(host="127.0.0.1", port=0, workspace_root=ROOT)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as resp:
                health = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(health["service"], "rattel_be")

            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/presets", timeout=5) as resp:
                presets = json.loads(resp.read().decode("utf-8"))["presets"]
                self.assertEqual(len(presets), 3)

            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/verify-snippet",
                data=json.dumps({"preset_id": "safe_wallet", "source": presets[0]["source"]}).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-Requested-With": "fetch"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                verified = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(verified["checks_passed"])
                self.assertEqual(verified["passed"], verified["smt"]["status"] == "PROVEN_ALL_X")
                self.assertGreaterEqual(len(verified["runtime_checks"]), 1)

            scan_req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/scan-workspace",
                data=b"{}",
                headers={"Content-Type": "application/json", "X-Requested-With": "fetch"},
                method="POST",
            )
            with urllib.request.urlopen(scan_req, timeout=5) as resp:
                scanned = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(scanned["passed"])
                self.assertGreaterEqual(scanned["total_contracted_functions"], 3)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
