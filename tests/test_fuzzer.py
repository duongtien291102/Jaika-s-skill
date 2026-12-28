"""Unit tests for Rattel's 0-token property/edge-case fuzzer."""

from __future__ import annotations

import json
import tempfile
from unittest.mock import patch
import threading
import unittest
import urllib.request
from pathlib import Path

from rattel_verify.fuzzer import discover_fuzz_targets, fuzz_project
from rattel_verify.project_runner import inspect_project
from rattel_verify.server import create_server


class TestRattelFuzzer(unittest.TestCase):
    def test_fuzz_passes_safe_pure_function(self) -> None:
        with tempfile.TemporaryDirectory() as td, patch.dict("os.environ", {"RATTEL_TRUSTED_PROJECT": td}):
            root = Path(td)
            (root / "math_ops.py").write_text(
                "def safe_add(a: int, b: int) -> int:\n"
                "    return a + b\n",
                encoding="utf-8",
            )
            rep = fuzz_project(root, max_cases=20, seed=7)
            self.assertTrue(rep["passed"])
            self.assertEqual(rep["targets_tested"], 1)
            self.assertEqual(rep["total_cases_run"], 20)
            self.assertEqual(rep["failures"], [])

    def test_fuzz_catches_zero_division_bug(self) -> None:
        with tempfile.TemporaryDirectory() as td, patch.dict("os.environ", {"RATTEL_TRUSTED_PROJECT": td}):
            root = Path(td)
            (root / "buggy.py").write_text(
                "def unsafe_div(a: int, b: int) -> float:\n"
                "    return a / b\n",
                encoding="utf-8",
            )
            rep = fuzz_project(root, max_cases=15, seed=42)
            self.assertFalse(rep["passed"])
            self.assertEqual(len(rep["failures"]), 1)
            self.assertEqual(rep["failures"][0]["exception"], "ZeroDivisionError")
            self.assertEqual(rep["failures"][0]["inputs"]["b"], "0")

    def test_fuzz_respects_contract_precondition_and_catches_broken_postcondition(self) -> None:
        with tempfile.TemporaryDirectory() as td, patch.dict("os.environ", {"RATTEL_TRUSTED_PROJECT": td}):
            root = Path(td)
            repo_root = Path(__file__).resolve().parents[1]
            (root / "wallet.py").write_text(
                "import sys\n"
                f"sys.path.insert(0, {str(repo_root)!r})\n"
                "from rattel_verify import contract\n\n"
                "@contract(\n"
                "    requires=[lambda balance, amount: balance >= 0 and amount > 0],\n"
                "    ensures=[lambda result, balance, amount: result == balance + amount],\n"
                ")\n"
                "def broken_deposit(balance: int, amount: int) -> int:\n"
                "    return balance + amount - 1\n",
                encoding="utf-8",
            )
            rep = fuzz_project(root, max_cases=20, seed=42)
            self.assertFalse(rep["passed"])
            self.assertGreater(rep["precondition_filtered"], 0)
            self.assertEqual(rep["failures"][0]["kind"], "contract_violation")

    def test_discover_skips_unsafe_side_effect_files(self) -> None:
        with tempfile.TemporaryDirectory() as td, patch.dict("os.environ", {"RATTEL_TRUSTED_PROJECT": td}):
            root = Path(td)
            (root / "side_effect.py").write_text(
                "import subprocess\n"
                "def run_cmd(cmd: str) -> str:\n"
                "    return cmd\n",
                encoding="utf-8",
            )
            targets = discover_fuzz_targets(root)
            self.assertEqual(targets, [])

    def test_inspect_project_with_run_fuzz_and_api_endpoint(self) -> None:
        with tempfile.TemporaryDirectory() as td, patch.dict("os.environ", {"RATTEL_TRUSTED_PROJECT": td}):
            root = Path(td)
            (root / "calc.py").write_text(
                "def clamp(x: int, lo: int, hi: int) -> int:\n"
                "    if lo > hi:\n"
                "        raise ValueError('invalid bounds')\n"
                "    return max(lo, min(x, hi))\n",
                encoding="utf-8",
            )
            rep = inspect_project(root, run_tests=False, run_fuzz=True, persist_history=False)
            self.assertFalse(rep["passed"])
            self.assertIn("fuzz", rep)
            self.assertTrue(any(i["scope"] == "fuzz" and i["kind"] == "pass" for i in rep["items"]))

            server = create_server("127.0.0.1", 0, workspace_root=root)
            port = server.server_address[1]
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            try:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/fuzz",
                    data=json.dumps({"folder": str(root), "cases": 15, "seed": 1}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-Requested-With": "fetch"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=10) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(resp.status, 200)
                self.assertTrue(body["passed"])
                self.assertEqual(body["targets_tested"], 1)
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
