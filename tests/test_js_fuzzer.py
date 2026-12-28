"""Tests for automatic JS/TS pure-function fuzzer and node --test coverage parsing."""
from __future__ import annotations

import shutil
import tempfile
from unittest.mock import patch
import unittest
from pathlib import Path

from rattel_verify.js_fuzzer import discover_js_fuzz_targets, fuzz_js_project, js_fuzz_to_inspect_items
from rattel_verify.test_runner_adapter import parse_runner_output


class TestJsFuzzerAndNodeCoverage(unittest.TestCase):
    def test_node_test_parses_experimental_coverage(self) -> None:
        out = """
ℹ tests 116
ℹ pass 116
ℹ fail 0
ℹ skipped 0
ℹ duration_ms 1234.56
ℹ start of coverage report
ℹ ----------------------------------------------------------------
ℹ file      | line % | branch % | funcs % | uncovered lines
ℹ all files |  84.62 |    80.00 |   75.00 |
ℹ end of coverage report
"""
        res = parse_runner_output("node_test", out, "", 0)
        self.assertTrue(res.parsed_ok)
        self.assertEqual(res.passed, 116)
        self.assertEqual(res.coverage, {"TOTAL": 84.62, "branches": 80.0, "funcs": 75.0})

    def test_js_fuzzer_skips_unsafe_imports_and_fuzzes_pure_ts(self) -> None:
        if shutil.which("node") is None:
            self.skipTest("node not available")
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"RATTEL_TRUSTED_PROJECT": tmp}):
            root = Path(tmp)
            src = root / "src"
            src.mkdir()
            (src / "math.ts").write_text(
                "export function clamp(x: number, lo: number, hi: number): number {\n"
                "  return Math.max(lo, Math.min(hi, x));\n"
                "}\n",
                encoding="utf-8",
            )
            (src / "unsafe.ts").write_text(
                "import fs from 'node:fs';\nexport function readIt(p: string) { return fs.readFileSync(p); }\n",
                encoding="utf-8",
            )
            files = ["src/math.ts", "src/unsafe.ts"]
            targets = discover_js_fuzz_targets(root, files)
            self.assertEqual(len(targets), 1)
            self.assertEqual(targets[0]["rel"], "src/math.ts")

            report = fuzz_js_project(root, files=files, max_cases=15, seed=7)
            self.assertIsNotNone(report)
            assert report is not None
            self.assertEqual(report["functions_fuzzed"], 1)
            self.assertEqual(report["cases_run"], 15)
            items = js_fuzz_to_inspect_items(report)
            self.assertEqual(items[-1]["scope"], "fuzz")
            self.assertEqual(items[-1]["kind"], "pass")


if __name__ == "__main__":
    unittest.main()
