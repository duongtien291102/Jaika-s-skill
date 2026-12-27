"""Multi-language project inventory, test discovery, and sandboxed runner (0 LLM tokens)."""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .contracts import verify_source_contracts_ast
from .history import save_report
from .security import is_sensitive_path, mask_secrets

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
    stack: list[Path] = [root]

    while stack:
        current = stack.pop()
        try:
            entries = sorted(current.iterdir(), key=lambda p: p.name)
        except OSError:
            continue
        for entry in entries:
            if entry.name.startswith(".") or entry.is_symlink():
                continue
            rel = entry.relative_to(root).as_posix()
            if entry.is_dir():
                if entry.name.lower() not in OMIT_DIRS:
                    stack.append(entry)
                continue
            if entry.name in ("package.json", "go.mod", "Cargo.toml", "pyproject.toml") or entry.name.endswith(".csproj"):
                manifests.append(rel)
            if CODE_EXT_RE.search(entry.name):
                if is_sensitive_path(rel):
                    excluded.append(rel)
                else:
                    files.append(rel)
    return sorted(files), sorted(manifests), sorted(excluded)


def _detect_test_plans(root: Path, files: list[str], manifests: list[str]) -> list[dict[str, Any]]:
    plans: list[dict[str, Any]] = []
    manifest_set = set(manifests)

    if "package.json" in manifest_set:
        try:
            pkg = json.loads((root / "package.json").read_text(encoding="utf-8-sig"))
            script = (pkg.get("scripts") or {}).get("test", "")
            if isinstance(script, str) and script.strip() and "no test specified" not in script.lower():
                cmd = _resolve_node_test_cmd(root, script)
                plans.append({"name": f"node test ({cmd[0]})", "cwd": str(root), "cmd": cmd})
        except UnsafeTestCommandError as exc:
            plans.append({"name": "node test (blocked)", "cwd": str(root), "cmd": [], "blocked_reason": str(exc)})
        except (OSError, json.JSONDecodeError):
            pass

    if "go.mod" in manifest_set:
        plans.append({"name": "go test -v ./...", "cwd": str(root), "cmd": ["go", "test", "-v", "./..."]})

    if "Cargo.toml" in manifest_set:
        plans.append({"name": "cargo test --offline", "cwd": str(root), "cmd": ["cargo", "test", "--offline"]})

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
            "cwd": str(root),
            "cmd": [py_exe, "-m", "unittest", "discover", "-s", start_dir, "-v"],
        })

    return plans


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
    try:
        proc = subprocess.run(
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
        tail = mask_secrets(raw_log[-6000:].strip())
        unavailable = bool(re.search(r"command not found|not recognized as an internal|No module named", raw_log, re.IGNORECASE))
        kind = "skip" if unavailable else ("pass" if proc.returncode == 0 else "fail")
        return {
            "kind": kind,
            "scope": "command",
            "title": plan["name"],
            "file": "",
            "detail": f"exit={proc.returncode}\n{tail}".strip(),
        }
    except FileNotFoundError:
        return {
            "kind": "skip",
            "scope": "command",
            "title": plan["name"],
            "file": "",
            "detail": f"Tool not installed: {plan['cmd'][0]}",
        }
    except subprocess.TimeoutExpired:
        return {
            "kind": "skip",
            "scope": "command",
            "title": plan["name"],
            "file": "",
            "detail": f"Timed out after {timeout_s}s.",
        }


def inspect_project(
    folder: str | Path,
    *,
    run_tests: bool = True,
    run_fuzz: bool = False,
    fuzz_cases: int = 25,
    fuzz_seed: int = 42,
    persist_history: bool = True,
    history_dir: Path | None = None,
) -> dict[str, Any]:
    """Scan a multi-language repository, check Rattle AST contracts, optionally run tests/fuzzing, and save history."""
    start = time.perf_counter()
    root = Path(folder).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Directory not found: {root}")

    files, manifests, excluded = inventory_project(root)
    items: list[dict[str, Any]] = []
    total_contract_fns = 0
    total_violations = 0

    for rel in files:
        if not rel.endswith(".py"):
            continue
        source = (root / rel).read_text(encoding="utf-8", errors="replace")
        res = verify_source_contracts_ast(source, filename=rel)
        total_contract_fns += len(res["functions"])
        for v in res["violations"]:
            total_violations += 1
            items.append({
                "kind": "fail",
                "scope": "contract",
                "file": rel,
                "title": f"{rel}:L{v['lineno']} [{v['capability']}]",
                "detail": v["message"],
            })

    if run_tests:
        plans = _detect_test_plans(root, files, manifests)
        if not plans:
            items.append({
                "kind": "skip",
                "scope": "command",
                "file": "",
                "title": "Project test suite",
                "detail": "No supported test runner manifest detected (Node, Go, Rust, Python, .NET).",
            })
        else:
            for plan in plans:
                items.append(_run_plan(plan))

    fuzz_report: dict[str, Any] | None = None
    if run_fuzz:
        from .fuzzer import fuzz_project, fuzz_to_inspect_items

        fuzz_report = fuzz_project(root, max_cases=fuzz_cases, seed=fuzz_seed, files=files)
        items.extend(fuzz_to_inspect_items(fuzz_report))

    has_fail = any(i["kind"] == "fail" for i in items)
    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    report: dict[str, Any] = {
        "project": root.name,
        "root": str(root),
        "date": datetime.now(timezone.utc).isoformat(),
        "passed": not has_fail,
        "source_files": len(files),
        "manifests": manifests,
        "excluded_sensitive": excluded,
        "total_contracted_functions": total_contract_fns,
        "total_violations": total_violations,
        "elapsed_ms": elapsed_ms,
        "items": items,
    }
    if fuzz_report is not None:
        report["fuzz"] = fuzz_report
    if persist_history:
        try:
            saved_path = save_report(report, history_dir=history_dir)
            report["history_id"] = saved_path.stem
        except OSError:
            pass
    return report
