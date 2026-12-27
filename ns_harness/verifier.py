"""0-token deterministic 4-gate workspace verifier."""

from __future__ import annotations

import ast
import re
import shlex
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .policy import (
    ActiveScope,
    NegativeSpacePolicy,
    check_path_access,
    load_active_scope,
    load_policy,
    truncate_for_context,
)

EXCLUDED_DIRS = {".git", "__pycache__", ".venv", "venv", "build", "dist", "node_modules"}
SCAN_EXTENSIONS = {".py", ".js", ".ts", ".json", ".md", ".yaml", ".yml", ".toml", ".sh", ".ps1"}


@dataclass
class CheckResult:
    name: str
    passed: bool
    details: list[str] = field(default_factory=list)


@dataclass
class VerificationReport:
    passed: bool
    checks: list[CheckResult]
    elapsed_ms: float = 0.0

    def compact_summary(self, max_chars: int = 1500) -> str:
        """Compact summary optimized for low-token Hydrogen/Carbon repair prompts."""
        lines = [f"VERIFICATION: {'PASS' if self.passed else 'FAIL'} ({self.elapsed_ms:.1f} ms)"]
        for chk in self.checks:
            lines.append(f"- {chk.name}: {'PASS' if chk.passed else 'FAIL'}")
            if not chk.passed:
                for detail in chk.details[:6]:
                    lines.append(f"  * {detail}")
        return truncate_for_context("\n".join(lines), max_chars=max_chars)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "elapsed_ms": self.elapsed_ms,
            "checks": [asdict(c) for c in self.checks],
            "compact_summary": self.compact_summary(),
        }


def _git_dirty_files(workspace_root: Path) -> list[str]:
    if not (workspace_root / ".git").exists():
        return []
    try:
        proc = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(workspace_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        if proc.returncode != 0:
            return []
        files: list[str] = []
        for line in proc.stdout.splitlines():
            if len(line) < 4:
                continue
            path_part = line[3:].strip()
            if " -> " in path_part:
                path_part = path_part.split(" -> ", 1)[1].strip()
            if path_part:
                files.append(path_part)
        return files
    except Exception:
        return []


def _iter_workspace_files(workspace_root: Path) -> list[Path]:
    found: list[Path] = []
    for item in sorted(workspace_root.rglob("*")):
        if not item.is_file():
            continue
        if any(part in EXCLUDED_DIRS for part in item.relative_to(workspace_root).parts):
            continue
        if item.suffix.lower() in SCAN_EXTENSIONS:
            found.append(item)
    return found


def _check_blast_radius(
    workspace_root: Path,
    policy: NegativeSpacePolicy,
    scope: ActiveScope | None,
    target_files: list[str] | None,
) -> CheckResult:
    candidates = sorted(set(_git_dirty_files(workspace_root) + list(target_files or [])))
    violations: list[str] = []
    for rel in candidates:
        decision, reason = check_path_access(rel, workspace_root, policy, scope=scope, mode="write")
        if decision == "deny":
            violations.append(reason)
    return CheckResult(name="blast_radius", passed=not violations, details=violations)


def _check_secrets_and_shortcuts(workspace_root: Path, policy: NegativeSpacePolicy) -> CheckResult:
    violations: list[str] = []
    compiled = [(label, re.compile(pattern)) for label, pattern in policy.forbidden_code_regexes.items()]
    for file_path in _iter_workspace_files(workspace_root):
        rel = file_path.relative_to(workspace_root).as_posix()
        if rel == ".agents/negative-space.json":
            continue
        content = file_path.read_text(encoding="utf-8", errors="replace")
        for lineno, line in enumerate(content.splitlines(), start=1):
            if "# ns-allow" in line:
                continue
            for label, regex in compiled:
                if regex.search(line):
                    violations.append(f"{rel}:L{lineno} matched forbidden rule '{label}'")
    return CheckResult(name="secrets_and_shortcuts", passed=not violations, details=violations)


def _check_python_ast_syntax(workspace_root: Path) -> CheckResult:
    violations: list[str] = []
    for py_file in _iter_workspace_files(workspace_root):
        if py_file.suffix.lower() != ".py":
            continue
        rel = py_file.relative_to(workspace_root).as_posix()
        source = py_file.read_text(encoding="utf-8", errors="replace")
        try:
            ast.parse(source, filename=rel)
        except SyntaxError as exc:
            violations.append(f"{rel}:L{exc.lineno or 1} SyntaxError: {exc.msg}")
    return CheckResult(name="python_ast_syntax", passed=not violations, details=violations)


def _check_unit_tests(workspace_root: Path, policy: NegativeSpacePolicy) -> CheckResult:
    cmd_str = policy.test_command.strip()
    if not cmd_str:
        return CheckResult(name="unit_tests", passed=True, details=["No test command configured."])
    parts = shlex.split(cmd_str, posix=True)
    if parts and parts[0] in ("python", "python3"):
        parts[0] = sys.executable
    try:
        proc = subprocess.run(
            parts,
            cwd=str(workspace_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        if proc.returncode == 0:
            return CheckResult(name="unit_tests", passed=True, details=[])
        combined = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        tail_lines = [line for line in combined.splitlines() if line.strip()][-10:]
        return CheckResult(name="unit_tests", passed=False, details=tail_lines or [f"Exit code {proc.returncode}"])
    except Exception as exc:
        return CheckResult(name="unit_tests", passed=False, details=[f"Test runner error: {exc}"])


def run_verification(
    workspace_root: Path,
    *,
    run_tests: bool = True,
    target_files: list[str] | None = None,
) -> VerificationReport:
    """Execute deterministic 0-token workspace verification gates."""
    start = time.perf_counter()
    root = workspace_root.resolve()
    policy = load_policy(root)
    scope = load_active_scope(root)

    checks = [
        _check_blast_radius(root, policy, scope, target_files),
        _check_secrets_and_shortcuts(root, policy),
    ]
    if policy.enforce_ast_syntax:
        checks.append(_check_python_ast_syntax(root))
    if run_tests:
        checks.append(_check_unit_tests(root, policy))

    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    return VerificationReport(passed=all(c.passed for c in checks), checks=checks, elapsed_ms=elapsed_ms)
