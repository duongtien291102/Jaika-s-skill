"""Structured multi-language test runner output parser (stdlib regex only)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


@dataclass
class TestResult:
    runner: str
    total: int
    passed: int
    failed: int
    skipped: int
    errors: int
    duration_ms: int | None
    coverage: dict[str, float] | None
    raw_tail: str
    parsed_ok: bool
    likely_flake: bool = False
    coverage_note: str | None = None


def _parse_jest_coverage(out: str) -> dict[str, float] | None:
    """Parse Jest text coverage table rows (File | % Stmts | % Branch | % Funcs | % Lines)."""
    cov: dict[str, float] = {}
    in_table = False
    for raw_line in out.splitlines():
        line = raw_line.strip()
        if "Stmts" in line and "Branch" in line and "|" in line:
            in_table = True
            continue
        if not in_table:
            continue
        if set(line) <= set("-| "):
            continue
        if "|" not in line:
            if cov:
                break
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 2:
            continue
        name = parts[0]
        try:
            stmts_pct = float(parts[1])
        except ValueError:
            continue
        if name:
            cov[name] = stmts_pct
    return cov or None


def _parse_jest(out: str) -> tuple[int, int, int, int, int, int | None, dict[str, float] | None, bool]:
    # Handle console.log noise and optional failed/skipped/todo segments in any order.
    tests_line_m = re.search(r"^Tests:\s+(.+)$", out, re.MULTILINE)
    if not tests_line_m:
        return 0, 0, 0, 0, 0, None, _parse_jest_coverage(out), False

    summary = tests_line_m.group(1)
    passed_m = re.search(r"(\d+)\s+passed", summary)
    failed_m = re.search(r"(\d+)\s+failed", summary)
    skipped_m = re.search(r"(\d+)\s+skipped", summary)
    total_m = re.search(r"(\d+)\s+total", summary)

    suites_line_m = re.search(r"^Test Suites:\s+(.+)$", out, re.MULTILINE)
    suite_failed = 0
    if suites_line_m:
        sf_m = re.search(r"(\d+)\s+failed", suites_line_m.group(1))
        if sf_m:
            suite_failed = int(sf_m.group(1))

    passed = int(passed_m.group(1)) if passed_m else 0
    failed = int(failed_m.group(1)) if failed_m else 0
    skipped = int(skipped_m.group(1)) if skipped_m else 0
    total = int(total_m.group(1)) if total_m else (passed + failed + skipped)

    time_m = re.search(r"^Time:\s*([\d.]+)\s*s", out, re.MULTILINE)
    duration_ms = int(float(time_m.group(1)) * 1000) if time_m else None
    parsed_ok = bool(total_m or passed_m or failed_m)
    errors = max(failed, suite_failed)
    return total, passed, failed, skipped, errors, duration_ms, _parse_jest_coverage(out), parsed_ok


def _parse_vitest(out: str) -> tuple[int, int, int, int, int, int | None, dict[str, float] | None, bool]:
    passed_m = re.search(r"Tests\s+(?:.*\s+)?(\d+)\s+passed", out)
    failed_m = re.search(r"Tests\s+(?:.*\s+)?(\d+)\s+failed", out)
    skipped_m = re.search(r"Tests\s+(?:.*\s+)?(\d+)\s+skipped", out)
    if not (passed_m or failed_m or skipped_m):
        return 0, 0, 0, 0, 0, None, None, False
    passed = int(passed_m.group(1)) if passed_m else 0
    failed = int(failed_m.group(1)) if failed_m else 0
    skipped = int(skipped_m.group(1)) if skipped_m else 0
    total = passed + failed + skipped
    dur_ms_m = re.search(r"Duration\s+([\d.]+)\s*ms", out)
    dur_s_m = re.search(r"Duration\s+([\d.]+)\s*s\b", out)
    duration_ms = (
        int(float(dur_ms_m.group(1)))
        if dur_ms_m
        else (int(float(dur_s_m.group(1)) * 1000) if dur_s_m else None)
    )
    return total, passed, failed, skipped, failed, duration_ms, None, True


def _parse_mocha(out: str) -> tuple[int, int, int, int, int, int | None, dict[str, float] | None, bool]:
    passed_m = re.search(r"(\d+)\s+passing", out)
    failed_m = re.search(r"(\d+)\s+failing", out)
    pending_m = re.search(r"(\d+)\s+pending", out)
    if not (passed_m or failed_m or pending_m):
        return 0, 0, 0, 0, 0, None, None, False
    passed = int(passed_m.group(1)) if passed_m else 0
    failed = int(failed_m.group(1)) if failed_m else 0
    skipped = int(pending_m.group(1)) if pending_m else 0
    dur_ms_m = re.search(r"\((\d+)ms\)", out)
    dur_s_m = re.search(r"\(([\d.]+)s\)", out)
    duration_ms = (
        int(dur_ms_m.group(1))
        if dur_ms_m
        else (int(float(dur_s_m.group(1)) * 1000) if dur_s_m else None)
    )
    return passed + failed + skipped, passed, failed, skipped, failed, duration_ms, None, True


def _parse_node_test_coverage(out: str) -> dict[str, float] | None:
    # Node --test --experimental-test-coverage table:
    # "ℹ all files      |  84.62 |    80.00 |   75.00 |"
    m = re.search(
        r"all files\s*\|\s*([\d.]+)\s*\|\s*([\d.]+)\s*\|\s*([\d.]+)",
        out,
        re.IGNORECASE,
    )
    if not m:
        return None
    return {
        "TOTAL": round(float(m.group(1)), 2),
        "branches": round(float(m.group(2)), 2),
        "funcs": round(float(m.group(3)), 2),
    }


def _parse_node_test(out: str) -> tuple[int, int, int, int, int, int | None, dict[str, float] | None, bool]:
    # Support both spec reporter ("ℹ tests X") and TAP summary ("# tests X").
    total_m = re.search(r"[ℹ#]\s*tests\s+(\d+)", out)
    pass_m = re.search(r"[ℹ#]\s*pass\s+(\d+)", out)
    fail_m = re.search(r"[ℹ#]\s*fail\s+(\d+)", out)
    skip_m = re.search(r"[ℹ#]\s*skipped\s+(\d+)", out)
    if not (total_m or pass_m or fail_m):
        return 0, 0, 0, 0, 0, None, None, False
    passed = int(pass_m.group(1)) if pass_m else 0
    failed = int(fail_m.group(1)) if fail_m else 0
    skipped = int(skip_m.group(1)) if skip_m else 0
    total = int(total_m.group(1)) if total_m else (passed + failed + skipped)
    dur_m = re.search(r"[ℹ#]\s*duration_ms\s+([\d.]+)", out)
    duration_ms = int(float(dur_m.group(1))) if dur_m else None
    return total, passed, failed, skipped, failed, duration_ms, _parse_node_test_coverage(out), True


def _parse_go_test(out: str) -> tuple[int, int, int, int, int, int | None, dict[str, float] | None, bool]:
    passed = len(re.findall(r"---\s+PASS:", out))
    failed = len(re.findall(r"---\s+FAIL:", out))
    skipped = len(re.findall(r"---\s+SKIP:", out))
    total = passed + failed + skipped
    cov_matches = [float(x) for x in re.findall(r"coverage:\s*([\d.]+)%", out)]
    if cov_matches:
        avg_cov = round(sum(cov_matches) / len(cov_matches), 2)
        coverage: dict[str, float] | None = {"TOTAL": avg_cov, "(package)": cov_matches[-1]}
    else:
        coverage = None
    parsed_ok = total > 0 or bool(re.search(r"^(?:ok|FAIL)\s+\S+\s+[\d.]+s", out, re.MULTILINE))
    return total, passed, failed, skipped, failed, None, coverage, parsed_ok


def _parse_cargo_test(out: str) -> tuple[int, int, int, int, int, int | None, dict[str, float] | None, bool]:
    matches = re.findall(
        r"test result:\s*\w+\.\s*(\d+)\s+passed;\s*(\d+)\s+failed;\s*(\d+)\s+ignored",
        out,
    )
    # Support cargo-tarpaulin ("XX.XX% coverage, N/M lines covered") and cargo-llvm-cov ("TOTAL ... XX.XX%").
    tarp_m = re.search(r"([\d.]+)%\s+coverage,\s*\d+/\d+\s+lines\s+covered", out)
    llvm_m = re.search(r"^TOTAL\s+.*?\s+([\d.]+)%\s*$", out, re.MULTILINE)
    coverage: dict[str, float] | None = None
    if tarp_m:
        coverage = {"TOTAL": float(tarp_m.group(1))}
    elif llvm_m:
        coverage = {"TOTAL": float(llvm_m.group(1))}
    if not matches and coverage is None:
        return 0, 0, 0, 0, 0, None, None, False
    passed = sum(int(m[0]) for m in matches)
    failed = sum(int(m[1]) for m in matches)
    skipped = sum(int(m[2]) for m in matches)
    return passed + failed + skipped, passed, failed, skipped, failed, None, coverage, True


def _parse_dotnet_test(out: str) -> tuple[int, int, int, int, int, int | None, dict[str, float] | None, bool]:
    m = re.search(r"Failed:\s*(\d+),\s*Passed:\s*(\d+),\s*Skipped:\s*(\d+)", out)
    if not m:
        return 0, 0, 0, 0, 0, None, None, False
    failed = int(m.group(1))
    passed = int(m.group(2))
    skipped = int(m.group(3))
    return passed + failed + skipped, passed, failed, skipped, failed, None, None, True


def _parse_pytest(out: str) -> tuple[int, int, int, int, int, int | None, dict[str, float] | None, bool]:
    passed_m = re.search(r"(\d+)\s+passed", out)
    failed_m = re.search(r"(\d+)\s+failed", out)
    skipped_m = re.search(r"(\d+)\s+skipped", out)
    error_m = re.search(r"(\d+)\s+error", out)
    if not (passed_m or failed_m or skipped_m or error_m):
        return 0, 0, 0, 0, 0, None, None, False
    passed = int(passed_m.group(1)) if passed_m else 0
    failed = int(failed_m.group(1)) if failed_m else 0
    skipped = int(skipped_m.group(1)) if skipped_m else 0
    errors = int(error_m.group(1)) if error_m else 0
    dur_m = re.search(r"\bin\s+([\d.]+)s\b", out)
    duration_ms = int(float(dur_m.group(1)) * 1000) if dur_m else None
    cov_m = re.search(r"^TOTAL\s+\d+\s+\d+\s+(?:\d+\s+\d+\s+)?(\d+)%", out, re.MULTILINE)
    coverage = {"TOTAL": float(cov_m.group(1))} if cov_m else None
    return passed + failed + skipped + errors, passed, failed, skipped, errors, duration_ms, coverage, True


def _parse_unittest(out: str) -> tuple[int, int, int, int, int, int | None, dict[str, float] | None, bool]:
    ran_m = re.search(r"Ran\s+(\d+)\s+tests?\s+in\s+([\d.]+)s", out)
    if not ran_m:
        return 0, 0, 0, 0, 0, None, None, False
    total = int(ran_m.group(1))
    duration_ms = int(float(ran_m.group(2)) * 1000)
    fail_m = re.search(r"failures=(\d+)", out)
    err_m = re.search(r"errors=(\d+)", out)
    skip_m = re.search(r"skipped=(\d+)", out)
    failed = int(fail_m.group(1)) if fail_m else 0
    errors = int(err_m.group(1)) if err_m else 0
    skipped = int(skip_m.group(1)) if skip_m else 0
    passed = max(0, total - failed - errors - skipped)
    return total, passed, failed, skipped, errors, duration_ms, None, True


_PARSERS = {
    "jest": _parse_jest,
    "vitest": _parse_vitest,
    "mocha": _parse_mocha,
    "node_test": _parse_node_test,
    "go_test": _parse_go_test,
    "cargo_test": _parse_cargo_test,
    "dotnet_test": _parse_dotnet_test,
    "pytest": _parse_pytest,
    "unittest": _parse_unittest,
}


def _load_jest_coverage_summary(path: Path | None) -> dict[str, float] | None:
    if path is None or not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    cov: dict[str, float] = {}
    for key, val in data.items():
        if not isinstance(val, dict):
            continue
        lines_pct = (val.get("lines") or {}).get("pct") if isinstance(val.get("lines"), dict) else None
        stmts_pct = (val.get("statements") or {}).get("pct") if isinstance(val.get("statements"), dict) else None
        pct = lines_pct if isinstance(lines_pct, (int, float)) else stmts_pct
        if isinstance(pct, (int, float)):
            cov["TOTAL" if key == "total" else str(key)] = float(pct)
    return cov or None


def _load_pytest_coverage_json(path: Path | None) -> dict[str, float] | None:
    if path is None or not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    cov: dict[str, float] = {}
    totals = data.get("totals")
    if isinstance(totals, dict) and isinstance(totals.get("percent_covered"), (int, float)):
        cov["TOTAL"] = round(float(totals["percent_covered"]), 2)
    files = data.get("files")
    if isinstance(files, dict):
        for fname, finfo in files.items():
            summary = finfo.get("summary") if isinstance(finfo, dict) else None
            if isinstance(summary, dict) and isinstance(summary.get("percent_covered"), (int, float)):
                cov[str(fname)] = round(float(summary["percent_covered"]), 2)
    return cov or None


def _load_go_coverage_profile(path: Path | None) -> dict[str, float] | None:
    if path is None or not path.is_file():
        return None
    go_bin = shutil.which("go")
    if not go_bin:
        return None
    try:
        out = subprocess.check_output(
            [go_bin, "tool", "cover", f"-func={path}"],
            text=True,
            stderr=subprocess.STDOUT,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"^total:\s+\(statements\)\s+([\d.]+)%", out, re.MULTILINE)
    if not m:
        return None
    return {"TOTAL": round(float(m.group(1)), 2)}


def _load_dotnet_cobertura_coverage(path_or_dir: Path | None) -> tuple[dict[str, float] | None, str | None]:
    if path_or_dir is None or not path_or_dir.exists():
        return None, None
    xml_path: Path | None = None
    if path_or_dir.is_file():
        xml_path = path_or_dir
    else:
        found = sorted(path_or_dir.rglob("coverage.cobertura.xml"))
        if found:
            xml_path = found[0]
    if xml_path is None:
        return None, None
    try:
        root = ET.parse(xml_path).getroot()
        lines_valid_raw = root.attrib.get("lines-valid")
        if lines_valid_raw is None:
            return None, None
        lines_valid = int(lines_valid_raw)
        if lines_valid == 0:
            note = (
                "Cobertura XML có lines-valid=0 — coverlet không đo được gì. "
                "Khả năng do repo chỉ có 1 .csproj (test assembly bị bỏ qua mặc định), "
                "hoặc không có <CollectCoverageFrom> trong csproj. "
                "Tách source thành Lib.csproj riêng + Test project có <ProjectReference> "
                "đến Lib.csproj để coverlet đo được."
            )
            return None, note
        line_rate = root.attrib.get("line-rate")
        if line_rate is None:
            return None, None
        return {"TOTAL": round(float(line_rate) * 100.0, 2)}, None
    except (OSError, ET.ParseError, ValueError):
        return None, None


def parse_runner_output(
    runner: str,
    stdout: str,
    stderr: str,
    exit_code: int,
    *,
    coverage_file: str | Path | None = None,
) -> TestResult:
    """Parse raw stdout/stderr from a supported test runner into a structured TestResult."""
    combined_raw = (stdout or "") + "\n" + (stderr or "")
    cleaned = _ANSI_RE.sub("", combined_raw)
    raw_tail = cleaned[-6000:].strip()

    parser = _PARSERS.get(runner)
    if parser is None:
        return TestResult(
            runner=runner,
            total=0,
            passed=0,
            failed=1 if exit_code != 0 else 0,
            skipped=0,
            errors=1 if exit_code != 0 else 0,
            duration_ms=None,
            coverage=None,
            raw_tail=raw_tail,
            parsed_ok=False,
        )

    total, passed, failed, skipped, errors, duration_ms, coverage, parsed_ok = parser(cleaned)
    likely_flake = False
    if exit_code == 124:
        likely_flake = True
    elif runner == "jest" and failed > 0 and re.search(r"Exceeded timeout|Timeout|canceled", cleaned, re.IGNORECASE):
        likely_flake = True
    coverage_note: str | None = None
    if coverage_file is not None:
        cov_path = Path(coverage_file)
        if runner in ("jest", "vitest"):
            file_cov = _load_jest_coverage_summary(cov_path)
        elif runner == "pytest":
            file_cov = _load_pytest_coverage_json(cov_path)
        elif runner == "go_test":
            file_cov = _load_go_coverage_profile(cov_path)
        elif runner == "dotnet_test":
            file_cov, coverage_note = _load_dotnet_cobertura_coverage(cov_path)
        else:
            file_cov = None
        if file_cov:
            coverage = file_cov
    if not parsed_ok:
        return TestResult(
            runner=runner,
            total=0,
            passed=0,
            failed=1,
            skipped=0,
            errors=1,
            duration_ms=duration_ms,
            coverage=coverage,
            raw_tail=raw_tail,
            parsed_ok=False,
            likely_flake=likely_flake,
            coverage_note=coverage_note,
        )

    return TestResult(
        runner=runner,
        total=total,
        passed=passed,
        failed=failed,
        skipped=skipped,
        errors=errors,
        duration_ms=duration_ms,
        coverage=coverage,
        raw_tail=raw_tail,
        parsed_ok=True,
        likely_flake=likely_flake,
        coverage_note=coverage_note,
    )
