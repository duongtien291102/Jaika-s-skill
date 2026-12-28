import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rattel_verify.test_runner_adapter import parse_runner_output  # noqa: E402


class TestRunnerAdapter(unittest.TestCase):
    def test_jest_pass_196(self) -> None:
        out = (
            "PASS __tests__/App.test.tsx\n"
            "Test Suites: 31 passed, 31 total\n"
            "Tests:       196 passed, 196 total\n"
            "Snapshots:   0 total\n"
            "Time:        5.74 s\n"
            "Ran all test suites.\n"
        )
        res = parse_runner_output("jest", out, "", 0)
        self.assertTrue(res.parsed_ok)
        self.assertEqual((res.total, res.passed, res.failed, res.skipped), (196, 196, 0, 0))
        self.assertEqual(res.duration_ms, 5740)
        self.assertIsNone(res.coverage)

    def test_jest_pass_with_console_noise(self) -> None:
        out = (
            "PASS src/Shared/__tests__/pendingApprovalsHelper.test.ts\n"
            "  ● Console\n"
            "    console.log\n"
            "      [pendingApprovalsHelper] fetch count failed: Error: network error\n"
            "PASS __tests__/BiometricLock.test.tsx\n"
            "Test Suites: 31 passed, 31 total\n"
            "Tests:       196 passed, 196 total\n"
            "Time:        5.74 s\n"
        )
        res = parse_runner_output("jest", out, "", 0)
        self.assertTrue(res.parsed_ok)
        self.assertEqual((res.total, res.passed, res.failed), (196, 196, 0))

    def test_jest_fail_without_skipped_token(self) -> None:
        out = (
            "Test Suites: 1 failed, 30 passed, 31 total\n"
            "Tests:       2 failed, 194 passed, 196 total\n"
            "Time:        6.12 s\n"
        )
        res = parse_runner_output("jest", out, "", 1)
        self.assertTrue(res.parsed_ok)
        self.assertEqual((res.total, res.passed, res.failed, res.skipped), (196, 194, 2, 0))
        self.assertEqual(res.duration_ms, 6120)

    def test_jest_with_coverage_table(self) -> None:
        out = (
            "----------|---------|----------|---------|---------|-------------------\n"
            "File      | % Stmts | % Branch | % Funcs | % Lines | Uncovered Line #s\n"
            "----------|---------|----------|---------|---------|-------------------\n"
            "All files |   84.5  |   72.0   |   90.0  |   84.5  |\n"
            "wallet.ts |   92.3  |   80.0   |  100.0  |   92.3  |\n"
            "----------|---------|----------|---------|---------|-------------------\n"
            "Test Suites: 1 passed, 1 total\n"
            "Tests:       4 passed, 4 total\n"
            "Time:        1.20 s\n"
        )
        res = parse_runner_output("jest", out, "", 0)
        self.assertTrue(res.parsed_ok)
        self.assertIsNotNone(res.coverage)
        self.assertEqual(res.coverage["All files"], 84.5)
        self.assertEqual(res.coverage["wallet.ts"], 92.3)

    def test_vitest_pass(self) -> None:
        out = (
            " Test Files  2 passed (2)\n"
            "      Tests  12 passed (12)\n"
            "   Duration  412ms\n"
        )
        res = parse_runner_output("vitest", out, "", 0)
        self.assertTrue(res.parsed_ok)
        self.assertEqual((res.total, res.passed, res.failed, res.skipped), (12, 12, 0, 0))
        self.assertEqual(res.duration_ms, 412)

    def test_pytest_pass_with_coverage(self) -> None:
        out = (
            "Name            Stmts   Miss Branch BrPart  Cover\n"
            "TOTAL             100     10     20      2    89%\n"
            "15 passed, 1 skipped in 0.42s\n"
        )
        res = parse_runner_output("pytest", out, "", 0)
        self.assertTrue(res.parsed_ok)
        self.assertEqual((res.total, res.passed, res.failed, res.skipped), (16, 15, 0, 1))
        self.assertEqual(res.duration_ms, 420)
        self.assertEqual(res.coverage, {"TOTAL": 89.0})

    def test_go_test_multi_package_accumulation(self) -> None:
        out = (
            "--- PASS: TestAdd (0.00s)\n"
            "--- PASS: TestSub (0.00s)\n"
            "ok  example.com/math  0.012s  coverage: 78.5% of statements\n"
            "--- PASS: TestAuth (0.00s)\n"
            "--- SKIP: TestLive (0.00s)\n"
            "ok  example.com/auth  0.020s  coverage: 91.0% of statements\n"
        )
        res = parse_runner_output("go_test", out, "", 0)
        self.assertTrue(res.parsed_ok)
        self.assertEqual((res.total, res.passed, res.failed, res.skipped), (4, 3, 0, 1))
        self.assertEqual(res.coverage, {"TOTAL": 84.75, "(package)": 91.0})

    def test_cargo_test_multi_binary_accumulation(self) -> None:
        out = (
            "test result: ok. 5 passed; 0 failed; 1 ignored; 0 measured; 0 filtered out\n"
            "test result: ok. 7 passed; 1 failed; 0 ignored; 0 measured; 0 filtered out\n"
        )
        res = parse_runner_output("cargo_test", out, "", 101)
        self.assertTrue(res.parsed_ok)
        self.assertEqual((res.total, res.passed, res.failed, res.skipped), (14, 12, 1, 1))

    def test_unrecognized_failure_sets_parsed_ok_false(self) -> None:
        res = parse_runner_output("jest", "FATAL: out of memory", "", 1)
        self.assertFalse(res.parsed_ok)
        self.assertEqual((res.total, res.passed, res.failed, res.errors), (0, 0, 1, 1))
        self.assertIn("out of memory", res.raw_tail)

    def test_empty_output_sets_parsed_ok_false(self) -> None:
        res = parse_runner_output("jest", "", "", 0)
        self.assertFalse(res.parsed_ok)
        self.assertEqual((res.total, res.passed, res.failed, res.errors), (0, 0, 1, 1))

    def test_jest_coverage_summary_json(self) -> None:
        import json, tempfile
        with tempfile.TemporaryDirectory() as tmp:
            cov_path = Path(tmp) / "coverage-summary.json"
            cov_path.write_text(
                json.dumps({
                    "total": {"lines": {"pct": 78.5}},
                    "src/wallet.ts": {"lines": {"pct": 92.0}},
                }),
                encoding="utf-8",
            )
            res = parse_runner_output(
                "jest",
                "Test Suites: 1 passed, 1 total\nTests: 4 passed, 4 total\nTime: 1.0 s\n",
                "",
                0,
                coverage_file=cov_path,
            )
            self.assertTrue(res.parsed_ok)
            self.assertIsNotNone(res.coverage)
            self.assertEqual(res.coverage["TOTAL"], 78.5)
            self.assertEqual(res.coverage["src/wallet.ts"], 92.0)

    def test_pytest_coverage_json(self) -> None:
        import json, tempfile
        with tempfile.TemporaryDirectory() as tmp:
            cov_path = Path(tmp) / "pytest-cov.json"
            cov_path.write_text(
                json.dumps({
                    "totals": {"percent_covered": 85.25},
                    "files": {"src/app.py": {"summary": {"percent_covered": 90.0}}},
                }),
                encoding="utf-8",
            )
            res = parse_runner_output("pytest", "5 passed in 0.2s\n", "", 0, coverage_file=cov_path)
            self.assertTrue(res.parsed_ok)
            self.assertIsNotNone(res.coverage)
            self.assertEqual(res.coverage["TOTAL"], 85.25)

    def test_compute_coverage_summary_strong_when_total_positive(self) -> None:
        from rattel_verify.project_runner import compute_coverage_summary
        cov = compute_coverage_summary(
            passed=True,
            items=[{"scope": "command", "kind": "pass", "test_result": {"coverage": {"TOTAL": 64.2}}}],
            total_contract_fns=0,
            total_integrity_warnings=0,
            run_tests=True,
            fuzz_report=None,
        )
        self.assertEqual(cov["verification_level"], "PASS_STRONG")

    def test_compute_coverage_summary_trivial_when_total_zero(self) -> None:
        from rattel_verify.project_runner import compute_coverage_summary
        cov = compute_coverage_summary(
            passed=True,
            items=[{"scope": "command", "kind": "pass", "test_result": {"coverage": {"TOTAL": 0.0}}}],
            total_contract_fns=0,
            total_integrity_warnings=0,
            run_tests=True,
            fuzz_report=None,
        )
        self.assertEqual(cov["verification_level"], "PASS_TRIVIAL")

    def test_jest_timeout_sets_likely_flake_true(self) -> None:
        out = (
            "Test Suites: 1 failed, 30 passed, 31 total\n"
            "Tests:       2 failed, 194 passed, 196 total\n"
            "Exceeded timeout of 5000 ms for a test.\n"
        )
        res = parse_runner_output("jest", out, "", 1)
        self.assertTrue(res.parsed_ok)
        self.assertTrue(res.likely_flake)

    def test_jest_normal_fail_sets_likely_flake_false(self) -> None:
        out = (
            "Test Suites: 1 failed, 30 passed, 31 total\n"
            "Tests:       1 failed, 195 passed, 196 total\n"
            "Expected: 2\nReceived: 3\n"
        )
        res = parse_runner_output("jest", out, "", 1)
        self.assertTrue(res.parsed_ok)
        self.assertFalse(res.likely_flake)

    def test_exit_code_124_sets_likely_flake_true(self) -> None:
        res = parse_runner_output("jest", "timed out", "", 124)
        self.assertTrue(res.likely_flake)

    def test_go_coverage_single_package(self) -> None:
        out = "--- PASS: TestA (0.00s)\nok  example.com/a  0.010s  coverage: 85.5% of statements\n"
        res = parse_runner_output("go_test", out, "", 0)
        self.assertTrue(res.parsed_ok)
        self.assertEqual(res.coverage["TOTAL"], 85.5)

    def test_go_coverage_multi_package_average(self) -> None:
        out = (
            "--- PASS: TestA (0.00s)\nok  example.com/a  0.010s  coverage: 80.0% of statements\n"
            "--- PASS: TestB (0.00s)\nok  example.com/b  0.010s  coverage: 100.0% of statements\n"
        )
        res = parse_runner_output("go_test", out, "", 0)
        self.assertEqual(res.coverage["TOTAL"], 90.0)

    def test_dotnet_cobertura_xml_coverage(self) -> None:
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            xml_dir = Path(tmp) / "run1"
            xml_dir.mkdir(parents=True)
            (xml_dir / "coverage.cobertura.xml").write_text(
                '<?xml version="1.0" encoding="utf-8"?><coverage lines-valid="100" lines-covered="85" line-rate="0.85"></coverage>',
                encoding="utf-8",
            )
            res = parse_runner_output("dotnet_test", "Passed!  - Failed: 0, Passed: 2, Skipped: 0\n", "", 0, coverage_file=Path(tmp))
            self.assertTrue(res.parsed_ok)
            self.assertEqual(res.coverage, {"TOTAL": 85.0})
            self.assertIsNone(res.coverage_note)

    def test_dotnet_cobertura_lines_valid_zero_returns_none_with_note(self) -> None:
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            xml_dir = Path(tmp) / "run1"
            xml_dir.mkdir(parents=True)
            (xml_dir / "coverage.cobertura.xml").write_text(
                '<?xml version="1.0" encoding="utf-8"?><coverage lines-valid="0" line-rate="0"></coverage>',
                encoding="utf-8",
            )
            res = parse_runner_output("dotnet_test", "Passed!  - Failed: 0, Passed: 2, Skipped: 0\n", "", 0, coverage_file=Path(tmp))
            self.assertTrue(res.parsed_ok)
            self.assertIsNone(res.coverage)
            self.assertIsNotNone(res.coverage_note)
            self.assertIn("lines-valid=0", res.coverage_note)

    def test_dotnet_cobertura_missing_lines_valid_returns_none(self) -> None:
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            xml_dir = Path(tmp) / "run1"
            xml_dir.mkdir(parents=True)
            (xml_dir / "coverage.cobertura.xml").write_text(
                '<?xml version="1.0" encoding="utf-8"?><coverage line-rate="0.5"></coverage>',
                encoding="utf-8",
            )
            res = parse_runner_output("dotnet_test", "Passed!  - Failed: 0, Passed: 2, Skipped: 0\n", "", 0, coverage_file=Path(tmp))
            self.assertTrue(res.parsed_ok)
            self.assertIsNone(res.coverage)
            self.assertIsNone(res.coverage_note)

    def test_dotnet_no_coverage_xml_returns_none(self) -> None:
        res = parse_runner_output("dotnet_test", "Passed!  - Failed: 0, Passed: 2, Skipped: 0\n", "", 0)
        self.assertTrue(res.parsed_ok)
        self.assertIsNone(res.coverage)

    def test_cargo_tarpaulin_coverage_parsed(self) -> None:
        out = (
            "test result: ok. 4 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out\n"
            "82.50% coverage, 33/40 lines covered\n"
        )
        res = parse_runner_output("cargo_test", out, "", 0)
        self.assertTrue(res.parsed_ok)
        self.assertEqual(res.coverage, {"TOTAL": 82.5})


if __name__ == "__main__":
    unittest.main()
