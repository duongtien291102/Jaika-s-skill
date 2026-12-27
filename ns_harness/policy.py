"""Negative-Space policy, cross-platform glob matching, scope locking, and token truncation."""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

POLICY_REL_PATH = Path(".agents") / "negative-space.json"
ACTIVE_SCOPE_REL_PATH = Path(".agents") / "active_scope.json"


@dataclass
class TokenBudgetPolicy:
    carbon_model: str = "gemini-4-carbon"
    hydrogen_model: str = "gemini-4-hydrogen"
    carbon_thinking: str = "high"
    hydrogen_thinking: str = "medium"
    max_carbon_calls: int = 3
    max_hydrogen_calls: int = 12
    max_hydrogen_retries_before_escalate: int = 2
    max_total_tokens: int = 120000
    max_tool_output_chars: int = 4000


@dataclass
class NegativeSpacePolicy:
    budget: TokenBudgetPolicy = field(default_factory=TokenBudgetPolicy)
    forbidden_paths: list[str] = field(
        default_factory=lambda: [
            ".env",
            ".env.*",
            "**/.env",
            "**/.env.*",
            "**/secrets/**",
            "*.pem",
            "*.key",
            ".git/**",
        ]
    )
    protected_paths: list[str] = field(
        default_factory=lambda: [".agents/negative-space.json", ".agents/hooks.json"]
    )
    blocked_command_regexes: list[str] = field(
        default_factory=lambda: [
            r"rm\s+-rf\s+/",
            r"git\s+reset\s+--hard",
            r"git\s+push\s+.*--force",
            r"del\s+/f\s+/s\s+/q",
            r"format\s+[a-zA-Z]:",
            r"\b(cat|type|Get-Content)\s+.*\.env\b",
            r"/opt/antigravity/tokens",
        ]
    )
    forbidden_code_regexes: dict[str, str] = field(
        default_factory=lambda: {
            "google_api_key": r"AIza[0-9A-Za-z_-]{35}",
            "openai_or_generic_sk": r"\bsk-[A-Za-z0-9]{20,}\b",
            "github_pat": r"\bghp_[A-Za-z0-9]{30,}\b",
            "silent_bare_except": r"except\s*:\s*pass\b",
        }
    )
    test_command: str = "python -m unittest discover -s tests -v"
    enforce_ast_syntax: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "budget": asdict(self.budget),
            "forbidden_paths": self.forbidden_paths,
            "protected_paths": self.protected_paths,
            "blocked_command_regexes": self.blocked_command_regexes,
            "forbidden_code_regexes": self.forbidden_code_regexes,
            "verification": {
                "test_command": self.test_command,
                "enforce_ast_syntax": self.enforce_ast_syntax,
            },
        }


@dataclass
class ActiveScope:
    task: str
    allowed_paths: list[str] = field(default_factory=list)
    invariants: list[str] = field(default_factory=list)
    test_files: list[str] = field(default_factory=list)
    forbidden_files: list[str] = field(default_factory=list)
    spec_hash: str = ""
    spec_locked: bool = False

    @classmethod
    def from_spec(cls, spec: Any) -> "ActiveScope":
        """Build a spec-locked ActiveScope whose allowed_paths cannot be widened by AI."""
        return cls(
            task=spec.task_id,
            allowed_paths=list(spec.allowed_paths),
            invariants=[inv.get("expr", "") for inv in spec.invariants if isinstance(inv, dict)],
            test_files=list(spec.test_files),
            forbidden_files=list(spec.forbidden_files),
            spec_hash=spec.spec_hash,
            spec_locked=True,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _strip_dot_slash(path_str: str) -> str:
    norm = path_str.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    return norm


def _glob_to_regex(pattern: str) -> re.Pattern[str]:
    norm = _strip_dot_slash(pattern)
    parts: list[str] = ["^"]
    i = 0
    n = len(norm)
    while i < n:
        ch = norm[i]
        if ch == "*":
            if i + 1 < n and norm[i + 1] == "*":
                if i + 2 < n and norm[i + 2] == "/":
                    # **/ matches zero or more directories (handles root-level files on Python <3.13 too).
                    parts.append("(?:.*/)?")
                    i += 3
                    continue
                parts.append(".*")
                i += 2
                continue
            parts.append("[^/]*")
            i += 1
        elif ch == "?":
            parts.append("[^/]")
            i += 1
        else:
            parts.append(re.escape(ch))
            i += 1
    parts.append("$")
    return re.compile("".join(parts))


def match_glob(rel_posix: str, pattern: str) -> bool:
    """Cross-platform glob matcher that normalizes slashes, case on Windows, and '**/' at root."""
    candidate = _strip_dot_slash(rel_posix)
    pat = _strip_dot_slash(pattern)
    if os.name == "nt":
        candidate = candidate.lower()
        pat = pat.lower()
    return bool(_glob_to_regex(pat).match(candidate))


def load_policy(workspace_root: Path) -> NegativeSpacePolicy:
    policy_path = workspace_root / POLICY_REL_PATH
    if not policy_path.is_file():
        return NegativeSpacePolicy()
    data = json.loads(policy_path.read_text(encoding="utf-8"))
    budget_data = data.get("budget") or {}
    ver_data = data.get("verification") or {}
    return NegativeSpacePolicy(
        budget=TokenBudgetPolicy(**{k: v for k, v in budget_data.items() if hasattr(TokenBudgetPolicy, k)}),
        forbidden_paths=list(data.get("forbidden_paths") or NegativeSpacePolicy().forbidden_paths),
        protected_paths=list(data.get("protected_paths") or NegativeSpacePolicy().protected_paths),
        blocked_command_regexes=list(data.get("blocked_command_regexes") or NegativeSpacePolicy().blocked_command_regexes),
        forbidden_code_regexes=dict(data.get("forbidden_code_regexes") or NegativeSpacePolicy().forbidden_code_regexes),
        test_command=str(ver_data.get("test_command") or "python -m unittest discover -s tests -v"),
        enforce_ast_syntax=bool(ver_data.get("enforce_ast_syntax", True)),
    )


def load_active_scope(workspace_root: Path) -> ActiveScope | None:
    scope_path = workspace_root / ACTIVE_SCOPE_REL_PATH
    if not scope_path.is_file():
        return None
    data = json.loads(scope_path.read_text(encoding="utf-8"))
    return ActiveScope(
        task=str(data.get("task") or ""),
        allowed_paths=list(data.get("allowed_paths") or []),
        invariants=list(data.get("invariants") or []),
        test_files=list(data.get("test_files") or []),
        forbidden_files=list(data.get("forbidden_files") or []),
        spec_hash=str(data.get("spec_hash") or ""),
        spec_locked=bool(data.get("spec_locked", False)),
    )


def save_active_scope(workspace_root: Path, scope: ActiveScope) -> Path:
    scope_path = workspace_root / ACTIVE_SCOPE_REL_PATH
    scope_path.parent.mkdir(parents=True, exist_ok=True)
    scope_path.write_text(json.dumps(scope.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return scope_path


def clear_active_scope(workspace_root: Path) -> None:
    scope_path = workspace_root / ACTIVE_SCOPE_REL_PATH
    if scope_path.exists():
        scope_path.unlink()


def check_path_access(
    path: str | Path,
    workspace_root: Path,
    policy: NegativeSpacePolicy,
    scope: ActiveScope | None = None,
    mode: str = "write",
) -> tuple[str, str]:
    """Return ('allow' | 'deny' | 'ask', reason) for a path access."""
    root = workspace_root.resolve()
    raw_str = str(path).replace("\\", "/")
    candidate = Path(path)
    resolved = candidate.resolve() if candidate.is_absolute() else (root / raw_str).resolve()

    try:
        rel_posix = resolved.relative_to(root).as_posix()
    except ValueError:
        return ("deny", f"Path escapes workspace root boundary: {path}")

    for pattern in policy.forbidden_paths:
        if match_glob(rel_posix, pattern):
            return ("deny", f"Path matches forbidden Negative-Space pattern '{pattern}': {rel_posix}")

    if mode == "write":
        for pattern in policy.protected_paths:
            if match_glob(rel_posix, pattern):
                return ("ask", f"Path is protected by policy ('{pattern}'); confirm before modifying: {rel_posix}")

        if scope is not None:
            for pattern in scope.forbidden_files:
                if match_glob(rel_posix, pattern):
                    return ("deny", f"Path '{rel_posix}' matches spec forbidden_files pattern '{pattern}'")
            for pattern in scope.test_files:
                if match_glob(rel_posix, pattern):
                    return ("deny", f"Path '{rel_posix}' is protected by spec test_files pattern '{pattern}'")
            if scope.allowed_paths:
                if not any(match_glob(rel_posix, pat) for pat in scope.allowed_paths):
                    return (
                        "deny",
                        f"Path '{rel_posix}' is outside active Carbon scope allowed_paths={scope.allowed_paths}",
                    )

    return ("allow", f"Path allowed ({mode}): {rel_posix}")


def check_command(
    command_line: str,
    workspace_root: Path,
    policy: NegativeSpacePolicy,
) -> tuple[str, str]:
    """Check a shell command against blocked Negative-Space regexes."""
    del workspace_root
    text = command_line.strip()
    if not text:
        return ("deny", "Empty command line is forbidden.")
    for pattern in policy.blocked_command_regexes:
        if re.search(pattern, text, re.IGNORECASE):
            return ("deny", f"Command blocked by Negative-Space rule '{pattern}'.")
    return ("allow", "Command passed Negative-Space policy check.")


def truncate_for_context(text: str, max_chars: int = 4000) -> str:
    """Head+tail truncate long tool output to prevent token bloat."""
    if len(text) <= max_chars:
        return text
    half = max(100, (max_chars - 80) // 2)
    omitted = len(text) - (2 * half)
    return f"{text[:half]}\n... [truncated {omitted} chars to save tokens] ...\n{text[-half:]}"
