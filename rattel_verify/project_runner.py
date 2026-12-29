"""Multi-language project inventory, test discovery, and local runner (0 LLM tokens)."""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import evidence, governor
from .contracts import verify_source_contracts_ast
from .smt_prover import is_z3_available, prove_source_smt, proof_summary
from .history import save_report
from .security import is_sensitive_path, mask_secrets
from .stack_detector import detect_stack
from .test_runner_adapter import parse_runner_output

OMIT_DIRS = frozenset({
    "node_modules", "vendor", "dist", "build", "target", "coverage", "pods",
    ".venv", "venv", "bin", "obj", "__pycache__", "generated", "docs",
    "release-artifacts", "artifacts", "testresults", ".git",
})

CODE_EXT_RE = re.compile(
    r"\.(?:[cm]?[jt]sx?|py|cs|go|rs|swift|kt|kts|java|vue|rb|php|dart|cpp|c|h|hpp|sh|ps1)$",
    re.IGNORECASE,
)
TEST_FILE_RE = re.compile(
    r"(?:^|/)(?:tests?|__tests__|spec)/|[._](?:test|spec)\.|(?:^|/)test_[^/]+\.py$",
    re.IGNORECASE,
)
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_SHELL_META_RE = re.compile(r"&&|\|\||[;|`<>]|\$\(")
_SAFE_ENV_KEYS = frozenset({
    "PATH", "HOME", "USERPROFILE", "TEMP", "TMP", "TMPDIR",
    "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "APPDATA", "LOCALAPPDATA",
    "PROGRAMFILES", "PROGRAMFILES(X86)", "NUMBER_OF_PROCESSORS",
    "COMSPEC", "PATHEXT", "LANG", "LC_ALL", "TZ",
})


class UnsafeTestCommandError(ValueError):
    """Raised when package.json scripts.test cannot be safely executed directly."""


def _build_safe_env() -> dict[str, str]:
    """Return a minimal allowlisted environment without secrets/API keys."""
    safe_env = {k: os.environ[k] for k in _SAFE_ENV_KEYS if k in os.environ}
    safe_env["CI"] = "true"
    safe_env.setdefault("NODE_ENV", "test")
    safe_env["FORCE_COLOR"] = "0"
    return safe_env


def _resolve_node_test_cmd(root: Path, test_cmd: str) -> list[str]:
    """Resolve package.json scripts.test to a direct binary call (skips npm pretest/posttest)."""
    cleaned = test_cmd.strip()
    if _SHELL_META_RE.search(cleaned):
        raise UnsafeTestCommandError(
            f"Blocked scripts.test containing shell metacharacters: {cleaned!r}"
        )
    try:
        tokens = shlex.split(cleaned, posix=(os.name != "nt"))
    except ValueError as exc:
        raise UnsafeTestCommandError(f"Could not parse scripts.test: {exc}") from exc
    if not tokens:
        raise UnsafeTestCommandError("Empty scripts.test")
    # Strip outer quotes preserved when posix=False on Windows.
    # Note: forward-slash globs like "test/**/*.test.ts" are handled natively by Node 21+.
    tokens = [t.strip('"').strip("'") for t in tokens if t.strip('"').strip("'")]

    # Unwrap npx / pnpx / npm exec / pnpm exec / yarn dlx.
    if tokens[0] in ("npx", "pnpx"):
        tokens = tokens[1:]
    elif tokens[0] in ("npm", "pnpm", "yarn") and len(tokens) >= 2 and tokens[1] in ("exec", "dlx"):
        tokens = tokens[2:]
    if not tokens:
        raise UnsafeTestCommandError("Empty command after unwrapping package executor")

    if tokens[0] == "node" and "--test" in tokens[1:]:
        if len(tokens) <= 2:
            raise UnsafeTestCommandError("node --test requires explicit path(s)")
        return tokens

    runner = Path(tokens[0]).name.lower()
    if runner in ("vitest", "jest", "mocha"):
        bin_dir = root / "node_modules" / ".bin"
        candidates = [bin_dir / f"{runner}.cmd", bin_dir / runner] if os.name == "nt" else [bin_dir / runner]
        for bin_path in candidates:
            if bin_path.is_file():
                return [str(bin_path), *tokens[1:]]

    raise UnsafeTestCommandError(
        "Unrecognized or unsafe Node test runner in package.json "
        f"(refused to run via npm to avoid pretest/posttest hooks): {cleaned!r}"
    )


def inventory_project(root: Path) -> tuple[list[str], list[str], list[str]]:
    """Return (code_files, manifests, excluded_sensitive_files) relative POSIX paths."""
    files: list[str] = []
    manifests: list[str] = []
    excluded: list[str] = []
    from .security import linked
    stack: list[Path] = [root]

    while stack:
        current = stack.pop()
        try:
            entries = sorted(current.iterdir(), key=lambda p: p.name)
        except OSError:
            continue
        for entry in entries:
            rel = entry.relative_to(root).as_posix()
            if is_sensitive_path(rel):
                excluded.append(rel)
                continue
            if entry.name.startswith(".") or linked(entry):
                continue
            if entry.is_dir():
                if entry.name.lower() not in OMIT_DIRS:
                    stack.append(entry)
                continue
            if not entry.is_file():
                continue
            if entry.name in ("package.json", "go.mod", "Cargo.toml", "pyproject.toml") or entry.name.endswith(".csproj"):
                manifests.append(rel)
            if CODE_EXT_RE.search(entry.name):
                files.append(rel)
    return sorted(files), sorted(manifests), sorted(excluded)


def _detect_test_plans(root: Path, files: list[str], manifests: list[str]) -> list[dict[str, Any]]:
    plans: list[dict[str, Any]] = []
    manifest_set = set(manifests)
    stack_info = detect_stack(root)

    if "package.json" in manifest_set:
        try:
            pkg = json.loads((root / "package.json").read_text(encoding="utf-8-sig"))
            script = (pkg.get("scripts") or {}).get("test", "")
            if isinstance(script, str) and script.strip() and "no test specified" not in script.lower():
                cmd = _resolve_node_test_cmd(root, script)
                cmd_name = Path(cmd[0]).name.lower()
                if "jest" in cmd_name:
                    runner_id = "jest"
                    if not any(flag.startswith("--maxWorkers") for flag in cmd):
                        cmd = [cmd[0], "--maxWorkers=2", *cmd[1:]]
                elif "vitest" in cmd_name:
                    runner_id = "vitest"
                elif "mocha" in cmd_name:
                    runner_id = "mocha"
                else:
                    runner_id = "node_test"
                plans.append({"name": f"node test ({cmd[0]})", "runner": runner_id, "cwd": str(root), "cmd": cmd})
        except UnsafeTestCommandError as exc:
            plans.append({"name": "node test (blocked)", "cwd": str(root), "cmd": [], "blocked_reason": str(exc)})
        except (OSError, json.JSONDecodeError):
            pass

    if "go.mod" in manifest_set:
        plans.append({"name": "go test -v ./...", "runner": "go_test", "cwd": str(root), "cmd": ["go", "test", "-v", "./..."]})

    if "Cargo.toml" in manifest_set:
        plans.append({"name": "cargo test --offline", "runner": "cargo_test", "cwd": str(root), "cmd": ["cargo", "test", "--offline"]})

    for csproj in [m for m in manifests if m.endswith(".csproj")]:
        proj_path = root / csproj
        try:
            xml = proj_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if re.search(r"Microsoft\.NET\.Test\.Sdk|<IsTestProject>\s*true", xml, re.IGNORECASE):
            if (proj_path.parent / "obj" / "project.assets.json").exists():
                plans.append({
                    "name": f"dotnet test {proj_path.name}",
                    "runner": "dotnet_test",
                    "cwd": str(proj_path.parent),
                    "cmd": ["dotnet", "test", proj_path.name, "--no-restore"],
                })

    has_py_tests = any(f.endswith(".py") and TEST_FILE_RE.search(f) for f in files)
    if has_py_tests:
        venv_py = root / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
        py_exe = str(venv_py) if venv_py.is_file() else sys.executable
        if (root / "tests").is_dir():
            start_dir = "tests"
        elif (root / "test").is_dir():
            start_dir = "test"
        else:
            start_dir = "."
        plans.append({
            "name": "python unittest discover",
            "runner": "unittest",
            "cwd": str(root),
            "cmd": [py_exe, "-m", "unittest", "discover", "-s", start_dir, "-v"],
        })

    if not plans and stack_info.test_command and stack_info.test_runner:
        plans.append({
            "name": f"{stack_info.test_runner} (stack fallback)",
            "runner": stack_info.test_runner,
            "cwd": str(root),
            "cmd": list(stack_info.test_command),
        })

    return plans


def _has_vitest_coverage_provider(root: Path) -> bool:
    nm = root / "node_modules" / "@vitest"
    return (nm / "coverage-v8").is_dir() or (nm / "coverage-istanbul").is_dir()


def _jest_disables_coverage(root: Path) -> bool:
    for cfg_name in ("jest.config.js", "jest.config.ts", "jest.config.mjs", "jest.config.cjs", "jest.config.json"):
        cfg_path = root / cfg_name
        if not cfg_path.is_file():
            continue
        try:
            raw = cfg_path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        if re.search(r"""collectCoverage["']?\s*:\s*false""", raw):
            return True
    pkg_path = root / "package.json"
    if pkg_path.is_file():
        try:
            pkg = json.loads(pkg_path.read_text(encoding="utf-8-sig", errors="replace"))
            jest_sec = pkg.get("jest") if isinstance(pkg, dict) else None
            if isinstance(jest_sec, dict) and jest_sec.get("collectCoverage") is False:
                return True
        except (OSError, json.JSONDecodeError):
            pass
    return False


def _run_plan(plan: dict[str, Any], timeout_s: int = 120) -> dict[str, Any]:
    if plan.get("blocked_reason"):
        return {
            "kind": "skip",
            "scope": "command",
            "title": plan["name"],
            "file": "",
            "detail": str(plan["blocked_reason"]),
        }
    env = _build_safe_env()
    runner_id = plan.get("runner")
    cov_dir: Path | None = None
    cov_file: Path | None = None
    coverage_note: str | None = None
    cmd = list(plan["cmd"])
    if runner_id == "jest" and not _jest_disables_coverage(Path(plan["cwd"])):
        if not any(flag.startswith("--coverage") for flag in cmd):
            cov_dir = Path(tempfile.mkdtemp(prefix="rattel_cov_"))
            cov_file = cov_dir / "coverage-summary.json"
            cmd = [cmd[0], "--coverage", "--coverageReporters=json-summary", "--coverageReporters=text", f"--coverageDirectory={cov_dir}", *cmd[1:]]
    elif runner_id == "vitest":
        if not any(flag.startswith("--coverage") for flag in cmd):
            if _has_vitest_coverage_provider(Path(plan["cwd"])):
                cov_dir = Path(tempfile.mkdtemp(prefix="rattel_cov_"))
                cov_file = cov_dir / "coverage-summary.json"
                cmd = [*cmd, "--coverage", "--coverage.reporter=json-summary", "--coverage.reporter=text", f"--coverage.reportsDirectory={cov_dir}"]
            else:
                coverage_note = "Chưa cài @vitest/coverage-v8 hoặc @vitest/coverage-istanbul; chạy test không đo coverage."
    elif runner_id == "node_test":
        if "--test" in cmd and not any("coverage" in flag for flag in cmd):
            idx = cmd.index("--test")
            cmd = [*cmd[: idx + 1], "--experimental-test-coverage", *cmd[idx + 1 :]]
    elif runner_id == "go_test":
        if not any(flag.startswith("-coverprofile") for flag in cmd):
            cov_dir = Path(tempfile.mkdtemp(prefix="rattel_gocov_"))
            cov_file = cov_dir / "go-coverage.out"
            cmd = [*cmd, f"-coverprofile={cov_file}"]
    elif runner_id == "dotnet_test":
        if not any(flag.startswith("--collect") for flag in cmd):
            cov_dir = Path(tempfile.mkdtemp(prefix="rattel_dncov_"))
            cov_file = cov_dir / "TestResults"
            cmd = [*cmd, "--collect:XPlat Code Coverage", f"--results-directory={cov_file}"]
    try:
        proc = governor.run(
            cmd,
            cwd=plan["cwd"],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
        )
        raw_stdout = proc.stdout or ""
        raw_stderr = proc.stderr or ""
        raw_log = ANSI_RE.sub("", raw_stdout + "\n" + raw_stderr)
        tail = mask_secrets(raw_log[-6000:].strip())
        kind = "pass" if proc.returncode == 0 else "fail"
        reason = None
        if proc.returncode:
            if "ModuleNotFoundError:" in raw_log:
                reason = "DEPENDENCY_MISSING"
            elif "ImportError:" in raw_log:
                reason = "APPLICATION_IMPORT_ERROR"
            else:
                reason = "EXECUTION_FAILURE"
        test_result = (
            asdict(parse_runner_output(
                str(runner_id),
                mask_secrets(raw_stdout),
                mask_secrets(raw_stderr),
                proc.returncode,
                coverage_file=cov_file,
            ))
            if runner_id
            else None
        )
        if test_result and test_result.get("parsed_ok") and kind == "pass":
            if not test_result["total"] or test_result["total"] == test_result["skipped"]:
                kind = "skip"
        if isinstance(test_result, dict) and coverage_note and not test_result.get("coverage_note"):
            test_result["coverage_note"] = coverage_note
        detail_text = f"exit={proc.returncode}\n{tail}".strip()
        if isinstance(test_result, dict) and test_result.get("likely_flake"):
            f_cnt = test_result.get("failed", 0)
            detail_text = (
                f"⚠ {f_cnt} test fail, khả năng do timeout/CPU contention, không phải bug logic. "
                "Chạy lại trên máy rảnh để xác nhận.\n"
                + detail_text
            )
        return {
            "kind": kind,
            "scope": "command",
            "title": plan["name"],
            "file": "",
            "detail": detail_text,
            "reason": reason,
            "test_result": test_result,
        }
    except FileNotFoundError:
        return {
            "kind": "skip",
            "scope": "command",
            "title": plan["name"],
            "file": "",
            "reason": "RUNNER_MISSING",
            "detail": f"Tool not installed: {cmd[0]}",
        }
    except subprocess.TimeoutExpired:
        return {
            "kind": "timeout",
            "scope": "command",
            "title": plan["name"],
            "file": "",
            "detail": f"Timed out after {timeout_s}s.",
        }
    finally:
        if cov_dir is not None and cov_dir.exists():
            shutil.rmtree(cov_dir, ignore_errors=True)


def compute_coverage_summary(
    *,
    passed: bool,
    items: list[dict[str, Any]],
    total_contract_fns: int,
    total_integrity_warnings: int,
    run_tests: bool,
    fuzz_report: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build verification_level, trivial_pass, coverage, and coverage_warnings."""
    tests_passed = sum(1 for i in items if i.get("scope") == "command" and i.get("kind") == "pass")
    tests_skipped = sum(1 for i in items if i.get("scope") == "command" and i.get("kind") == "skip")
    tests_failed = sum(1 for i in items if i.get("scope") == "command" and i.get("kind") == "fail")
    fuzz_ran = bool(
        fuzz_report is not None
        and (fuzz_report.get("targets_tested", 0) > 0 or fuzz_report.get("total_cases_run", 0) > 0)
    )
    trivial_pass = passed and total_contract_fns == 0 and tests_passed == 0 and not fuzz_ran
    coverage_warnings: list[str] = []
    if total_contract_fns == 0:
        coverage_warnings.append("0 @contract functions found")
    if run_tests and tests_passed == 0:
        coverage_warnings.append("0 test suites passed")
    elif not run_tests:
        coverage_warnings.append("Tests were skipped (run_tests=False)")
    if not fuzz_ran:
        coverage_warnings.append("Auto-Fuzz skipped or found no fuzzable functions")
    if total_integrity_warnings > 0:
        coverage_warnings.append(f"{total_integrity_warnings} proof-integrity warning(s) found")
    if trivial_pass:
        coverage_warnings.append("Trivial PASS: passed with 0 @contract, 0 passing tests, and no fuzzing")

    # Inspect structured TestResult coverage if available (from jest/vitest/pytest).
    cov_totals = [
        float(i["test_result"]["coverage"]["TOTAL"])
        for i in items
        if i.get("scope") == "command"
        and isinstance(i.get("test_result"), dict)
        and isinstance(i["test_result"].get("coverage"), dict)
        and isinstance(i["test_result"]["coverage"].get("TOTAL"), (int, float))
    ]
    has_positive_cov = any(pct > 0 for pct in cov_totals)
    all_zero_cov = bool(cov_totals) and all(pct == 0 for pct in cov_totals)

    if not passed:
        verification_level = "FAIL"
    elif trivial_pass or all_zero_cov:
        verification_level = "PASS_TRIVIAL"
    elif has_positive_cov and total_integrity_warnings == 0:
        verification_level = "PASS_STRONG"
    elif coverage_warnings:
        verification_level = "PASS_PARTIAL"
    else:
        verification_level = "PASS_STRONG"

    return {
        "verification_level": verification_level,
        "trivial_pass": trivial_pass,
        "integrity_warnings_count": total_integrity_warnings,
        "coverage": {
            "contracted_functions": total_contract_fns,
            "tests_passed": tests_passed,
            "tests_skipped": tests_skipped,
            "tests_failed": tests_failed,
            "fuzz_ran": fuzz_ran,
            "integrity_warnings": total_integrity_warnings,
        },
        "coverage_warnings": coverage_warnings,
    }


def _find_node_bin(root: Path, name: str) -> Path | None:
    bin_dir = root / "node_modules" / ".bin"
    candidates = [bin_dir / f"{name}.cmd", bin_dir / name] if os.name == "nt" else [bin_dir / name]
    for path in candidates:
        if path.is_file():
            return path
    return None


def _detect_static_plans(root: Path, manifests: list[str]) -> list[dict[str, Any]]:
    plans: list[dict[str, Any]] = []
    manifest_set = set(manifests)
    if (root / "tsconfig.json").is_file():
        tsc = _find_node_bin(root, "tsc")
        if tsc is not None:
            plans.append({
                "name": "typecheck (tsc --noEmit)",
                "cwd": str(root),
                "cmd": [str(tsc), "--noEmit"],
                "fail_kind": "fail",
            })
    eslint_cfgs = ("eslint.config.js", "eslint.config.mjs", "eslint.config.cjs", "eslint.config.ts", ".eslintrc", ".eslintrc.js", ".eslintrc.json", ".eslintrc.cjs")
    if any((root / cfg).is_file() for cfg in eslint_cfgs):
        eslint = _find_node_bin(root, "eslint")
        if eslint is not None:
            plans.append({
                "name": "lint (eslint)",
                "cwd": str(root),
                "cmd": [str(eslint), "."],
                "fail_kind": "warn",
            })
    if "go.mod" in manifest_set:
        plans.append({
            "name": "go vet ./...",
            "cwd": str(root),
            "cmd": ["go", "vet", "./..."],
            "fail_kind": "fail",
        })
    return plans


def _run_static_plan(plan: dict[str, Any], timeout_s: int = 60) -> dict[str, Any]:
    env = _build_safe_env()
    try:
        proc = governor.run(
            plan["cmd"],
            cwd=plan["cwd"],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
        )
        raw_log = ANSI_RE.sub("", (proc.stdout or "") + "\n" + (proc.stderr or ""))
        tail = mask_secrets(raw_log[-3000:].strip())
        kind = "pass" if proc.returncode == 0 else str(plan.get("fail_kind") or "warn")
        return {
            "kind": kind,
            "scope": "static",
            "title": plan["name"],
            "file": "",
            "detail": f"exit={proc.returncode}\n{tail}".strip() if tail else f"exit={proc.returncode}",
        }
    except FileNotFoundError:
        return {
            "kind": "skip",
            "scope": "static",
            "title": plan["name"],
            "file": "",
            "detail": f"Tool not installed: {plan['cmd'][0]}",
        }
    except subprocess.TimeoutExpired:
        return {
            "kind": "warn",
            "scope": "static",
            "title": plan["name"],
            "file": "",
            "detail": f"Timed out after {timeout_s}s",
        }


def collect_proofs(source, rel, proof_functions, items, *, solver_ms=2000, trusted_replay=False):
    smt = prove_source_smt(source, filename=rel, timeout_ms=solver_ms, trusted_replay=trusted_replay)
    for fn in smt["functions"]:
        fn["file"] = rel
        proof_functions.append(fn)
        status = fn["status"]
        kind = {"PROVEN_ALL_X": "pass", "COUNTEREXAMPLE": "fail"}.get(status, "warn")
        detail = fn["detail"]
        if fn["counterexample"] is not None:
            detail += "\nPhản ví dụ: " + json.dumps(fn["counterexample"], ensure_ascii=False)
        from .evidence import proof_scope
        detail += "\n" + proof_scope(fn)
        items.append(dict(scope="z3", kind=kind, file=rel, title=f"{rel}:{fn['lineno']} · {fn['function']} · {status}", detail=detail))


def tracked_inputs(root, files, manifests):
    return files + manifests + [str(p.relative_to(root)) for p in root.iterdir()
                                   if p.is_file() and (p.name.endswith(".lock") or p.name in ("package-lock.json","requirements.txt","tsconfig.json","Cargo.lock"))]


def _inspect_project(
    folder: str | Path,
    *,
    run_tests: bool = True,
    run_static: bool = True,
    run_fuzz: bool = False,
    fuzz_cases: int = 25,
    fuzz_seed: int = 42,
    persist_history: bool = True,
    history_dir: Path | None = None,
    python_executable: str | None = None,
    trusted_replay: bool = False,
    solver_ms: int = 2000,
) -> dict[str, Any]:
    """Scan a multi-language repository, check Rattle AST contracts, optionally run tests/fuzzing, and save history."""
    start = time.perf_counter()
    root = Path(folder).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Directory not found: {root}")

    from .trust import trusted_project
    trusted_at_start = trusted_project(root)
    trusted_replay = trusted_replay and trusted_at_start
    files, manifests, excluded = inventory_project(root)
    items: list[dict[str, Any]] = []
    tracked = tracked_inputs(root, files, manifests)
    initial_snapshot = evidence.snapshot(root, tracked)
    proof_functions = []
    total_contract_fns = 0
    total_violations = 0
    total_integrity_warnings = 0

    for rel in files:
        if governor.active.get():
            governor.active.get().check()
        if not rel.endswith(".py"):
            continue
        source = (root / rel).read_text(encoding="utf-8", errors="replace")
        res = verify_source_contracts_ast(source, filename=rel)
        total_contract_fns += len(res["functions"])
        if res["functions"]:
            collect_proofs(source, rel, proof_functions, items, solver_ms=solver_ms, trusted_replay=trusted_replay)
        for v in res["violations"]:
            total_violations += 1
            items.append({
                "kind": "fail",
                "scope": "contract",
                "file": rel,
                "title": f"{rel}:L{v['lineno']} [{v['capability']}]",
                "detail": v["message"],
            })
        for w in res.get("integrity_warnings", []):
            total_integrity_warnings += 1
            items.append({
                "kind": "warn",
                "scope": "integrity",
                "file": rel,
                "title": f"{rel}:L{w['lineno']} [{w['rule']}]",
                "detail": w["message"],
            })

    if not trusted_project(root) and (run_tests or run_static or run_fuzz):
        items.append(dict(kind="skip", scope="command", file="", title="Project execution",
                          detail="Untrusted project. Set RATTEL_TRUSTED_PROJECT to its absolute path to enable execution."))
        run_tests = run_static = run_fuzz = False

    if run_tests:
        stack_info = detect_stack(root)
        plans = _detect_test_plans(root, files, manifests)
        if not plans:
            detail_msg = "No supported test runner manifest detected (Node, Go, Rust, Python, .NET)."
            if stack_info.needs_install:
                detail_msg = (
                    "Repo cần cài dependency (npm install / pip install -r requirements.txt). "
                    "Pipeline không tự chạy lệnh cài đặt vì lý do an toàn.\n"
                    + detail_msg
                )
            items.append({
                "kind": "skip",
                "scope": "command",
                "file": "",
                "title": "Project test suite",
                "detail": detail_msg,
                "needs_install": bool(stack_info.needs_install),
            })
        else:
            for plan in plans:
                if python_executable and plan["name"] == "python unittest discover":
                    plan["cmd"][0] = python_executable
                item = _run_plan(plan)
                if item.get("kind") == "skip" and stack_info.needs_install:
                    item["detail"] = (
                        "Repo cần cài dependency (npm install / pip install -r requirements.txt). "
                        "Pipeline không tự chạy lệnh cài đặt vì lý do an toàn.\n"
                        + item["detail"]
                    )
                    item["needs_install"] = True
                items.append(item)

    if run_static:
        for s_plan in _detect_static_plans(root, manifests):
            items.append(_run_static_plan(s_plan))

    fuzz_report: dict[str, Any] | None = None
    js_fuzz_report: dict[str, Any] | None = None
    if run_fuzz:
        from .fuzzer import fuzz_project, fuzz_to_inspect_items
        from .js_fuzzer import fuzz_js_project, js_fuzz_to_inspect_items

        fuzz_report = fuzz_project(root, max_cases=fuzz_cases, seed=fuzz_seed, files=files)
        items.extend(fuzz_to_inspect_items(fuzz_report))
        js_fuzz_report = fuzz_js_project(root, files=files, max_cases=fuzz_cases, seed=fuzz_seed)
        if js_fuzz_report is not None:
            items.extend(js_fuzz_to_inspect_items(js_fuzz_report))

    smt_summary = proof_summary(proof_functions, available=is_z3_available())
    counts = smt_summary["counts"]
    detail = (f"Đã chứng minh: {counts['PROVEN_ALL_X']} · Phản ví dụ: {counts['COUNTEREXAMPLE']} · "
              f"Chưa kết luận: {counts['UNVERIFIED']} · Ngoài phạm vi: {counts['UNSUPPORTED']}")
    if not is_z3_available():
        detail += " · Thiếu z3-solver"
    items.append(dict(scope="z3", kind="info", file="", title="Z3 · " + smt_summary["status"], detail=detail))
    command_results = [i["kind"] for i in items if i["scope"] == "command"]
    test_status = ("FAIL" if "fail" in command_results else "TIMEOUT" if "timeout" in command_results else "PASS" if command_results and
                   all(k == "pass" for k in command_results) else "NOT_RUN" if not run_tests else "INCOMPLETE")
    has_fail = any(i["kind"] == "fail" for i in items)
    passed = not has_fail
    effective_fuzz_report = fuzz_report
    if js_fuzz_report is not None and not (effective_fuzz_report and effective_fuzz_report.get("functions_fuzzed")):
        effective_fuzz_report = {
            "functions_fuzzed": js_fuzz_report["functions_fuzzed"],
            "cases_run": js_fuzz_report["cases_run"],
            "failures": js_fuzz_report["findings"],
        }
    cov = compute_coverage_summary(
        passed=passed,
        items=items,
        total_contract_fns=total_contract_fns,
        total_integrity_warnings=total_integrity_warnings,
        run_tests=run_tests,
        fuzz_report=effective_fuzz_report,
    )

    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    report: dict[str, Any] = {
        "project": root.name,
        "root": str(root),
        "date": datetime.now(timezone.utc).isoformat(),
        "passed": passed,
        **cov,
        "test_status": test_status,
        "smt": {**smt_summary, "functions": proof_functions, "available": is_z3_available()},
        "source_files": len(files),
        "manifests": manifests,
        "excluded_sensitive": excluded,
        "total_contracted_functions": total_contract_fns,
        "total_violations": total_violations,
        "elapsed_ms": elapsed_ms,
        "items": items,
    }
    report["evidence"] = evidence.identity(root, initial_snapshot, proof_functions, dict(
        tests=run_tests, static=run_static, fuzz=run_fuzz, seed=fuzz_seed, cases=fuzz_cases, solver_ms=solver_ms,
        trusted_replay=trusted_replay, python_executable=python_executable))
    final_files, final_manifests, _ = inventory_project(root)
    if (files != final_files or manifests != final_manifests or
            initial_snapshot != evidence.snapshot(root, tracked_inputs(root, final_files, final_manifests))):
        report["incomplete_reason"] = "SOURCE_CHANGED_DURING_RUN"
    report["evidence"]["runner_versions"] = evidence.runner_versions(root, items)
    report["evidence"]["trusted_at_start"] = trusted_at_start
    report["generated_tests_pending_review"] = list(evidence.generated_test_markers(root, files))
    evidence.apply_gate(report)
    if fuzz_report is not None:
        report["fuzz"] = fuzz_report
    if persist_history:
        try:
            saved_path = save_report(report, history_dir=history_dir)
            report["history_id"] = saved_path.stem
        except OSError:
            pass
    return report

def inspect_project(folder, *, profile=None, budget=None, cancel=None, **options):
    """Profiles restrict execution, never the meaning of proof statuses."""
    selected = (profile or "STANDARD").upper()
    presets = {"QUICK": (60, 20, 512), "STANDARD": (300, 120, 2048),
               "DEEP": (900, 240, 2560), "CUSTOM": (300, 120, 2048)}
    if selected not in presets:
        raise ValueError("Unknown verification profile")
    seconds, task, ram = presets[selected]
    limits = dict(seconds=seconds, task_seconds=task, memory_mb=ram)
    if budget:
        if selected != "CUSTOM" or set(budget)-set(limits)-{"output_bytes"}:
            raise ValueError("Budget overrides require a CUSTOM profile")
        if any(type(v) not in (int,float) or not 0 < v <= 10000000 for v in budget.values()):
            raise ValueError("Invalid budget")
        limits.update(budget)
    control = governor.Budget(**limits, cancel=cancel)
    if selected == "QUICK":
        options.update(run_fuzz=False, run_static=False, solver_ms=250)
    if selected == "DEEP":
        options.setdefault("run_fuzz",True)
        options.setdefault("fuzz_cases",100)
    persist = options.pop("persist_history",True)
    token = governor.active.set(control)
    acquired = False
    root = Path(folder).resolve()
    try:
        while not acquired:
            control.check()
            acquired = governor.slot.acquire(timeout=.05)
        report = _inspect_project(root, persist_history=False, **options)
        control.check()
    except governor.BudgetExceeded as exc:
        reason = str(exc)
        timed_out = reason in ("TASK_TIMEOUT", "RUN_TIMEOUT")
        report = dict(root=str(root), project=root.name, date=datetime.now(timezone.utc).isoformat(),
                      passed=False, quality_gate="INCOMPLETE", verification_level="INCOMPLETE",
                      timed_out=timed_out, test_status="TIMEOUT" if timed_out else "INCOMPLETE", source_files=0, total_violations=0, excluded_sensitive=[],
                      incomplete_reason=reason, smt={"status":"INCOMPLETE","functions":[]},
                      elapsed_ms=round(control.stats()["duration_s"]*1000), items=[
                          dict(scope="command",kind="timeout" if timed_out else "skip",title="Resource governor",detail=reason)])
        report["evidence"] = evidence.identity(root, {}, [], {"observation":"interrupted; snapshot unavailable"})
        report["evidence"]["source_fingerprint"] = None
    finally:
        if acquired:
            governor.slot.release()
        governor.active.reset(token)
    if "contract_status" not in report:
        evidence.apply_gate(report)
    report["resources"] = control.stats()
    report["profile"] = selected
    report["evidence"]["configuration"].update(profile=selected, budget=limits)
    if persist:
        try:
            report["history_id"] = save_report(report, history_dir=options.get("history_dir")).stem
        except OSError:
            pass
    return report
