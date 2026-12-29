"""Sandboxed coding agent tools with explicit Negative-Space tool descriptions."""

from __future__ import annotations

import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

from .policy import (
    ActiveScope,
    NegativeSpacePolicy,
    check_command,
    check_path_access,
    load_active_scope,
    load_policy,
    truncate_for_context,
)
from .verifier import run_verification

EXCLUDED_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules"}


class CodingSandbox:
    """Bounded workspace tool runtime enforcing Negative-Space guardrails."""

    def __init__(self, workspace_root: Path, policy: NegativeSpacePolicy | None = None) -> None:
        self.workspace_root = workspace_root.resolve()
        self.policy = policy or load_policy(self.workspace_root)

    def _scope(self) -> ActiveScope | None:
        return load_active_scope(self.workspace_root)

    def list_files(self, subdir: str = ".") -> str:
        decision, reason = check_path_access(subdir, self.workspace_root, self.policy, mode="read")
        if decision == "deny":
            return f"DENIED: {reason}"
        target = (self.workspace_root / subdir).resolve()
        if not target.is_dir():
            return f"ERROR: Directory not found: {subdir}"
        entries: list[str] = []
        for item in sorted(target.rglob("*")):
            if any(part in EXCLUDED_DIRS for part in item.relative_to(self.workspace_root).parts):
                continue
            if item.is_file():
                entries.append(item.relative_to(self.workspace_root).as_posix())
        return truncate_for_context("\n".join(entries) or "(empty)", self.policy.budget.max_tool_output_chars)

    def read_file(self, path: str, start_line: int = 1, end_line: int | None = None) -> str:
        decision, reason = check_path_access(path, self.workspace_root, self.policy, mode="read")
        if decision == "deny":
            return f"DENIED: {reason}"
        from .integrity import is_private_path
        raw = self.workspace_root / path
        target = raw.resolve()
        if ((not target.is_relative_to(self.workspace_root)) or is_private_path(Path(path))
                or raw.is_symlink() or any(parent.is_symlink() or getattr(parent, "is_junction", lambda: False)()
                                          for parent in raw.parents if parent != self.workspace_root)):
            return "DENIED: CONTEXT_EXPANSION_DENIED"
        if not target.is_file():
            return f"ERROR: File not found: {path}"
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        s = max(1, int(start_line))
        # Default cap of 200 lines prevents dumping giant files into LLM context.
        e = min(len(lines), int(end_line) if end_line is not None else s + 199)
        sliced = [f"{idx}: {lines[idx - 1]}" for idx in range(s, e + 1)]
        header = f"FILE {path} (lines {s}-{e} of {len(lines)})"
        return truncate_for_context("\n".join([header] + sliced), self.policy.budget.max_tool_output_chars)

    def write_file(self, path: str, content: str) -> str:
        raw_target = self.workspace_root / path
        if raw_target.is_symlink():
            return f"DENIED: Refusing to write through symlink: {path}"
        decision, reason = check_path_access(
            path, self.workspace_root, self.policy, scope=self._scope(), mode="write"
        )
        if decision != "allow":
            prefix = "DENIED" if decision == "deny" else decision.upper()
            return f"{prefix}: {reason}"
        target = (self.workspace_root / path).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"OK: Wrote {len(content)} chars to {path}"

    def replace_in_file(self, path: str, old_text: str, new_text: str) -> str:
        """Surgical exact-string replacement to avoid rewriting full files and save tokens."""
        raw_target = self.workspace_root / path
        if raw_target.is_symlink():
            return f"DENIED: Refusing to edit through symlink: {path}"
        decision, reason = check_path_access(
            path, self.workspace_root, self.policy, scope=self._scope(), mode="write"
        )
        if decision != "allow":
            prefix = "DENIED" if decision == "deny" else decision.upper()
            return f"{prefix}: {reason}"
        target = (self.workspace_root / path).resolve()
        if not target.is_file():
            return f"ERROR: File not found: {path}"
        content = target.read_text(encoding="utf-8")
        count = content.count(old_text)
        if count == 0:
            return f"ERROR: Target text not found in {path}; read the relevant slice before retrying."
        if count > 1:
            return f"ERROR: Target text matched {count} times in {path}; include more context to make it unique."
        updated = content.replace(old_text, new_text, 1)
        target.write_text(updated, encoding="utf-8")
        return f"OK: Replaced 1 block in {path}"

    def run_sandbox_command(self, command_line: str) -> str:
        decision, reason = check_command(command_line, self.workspace_root, self.policy)
        if decision != "allow":
            return f"DENIED: {reason}"
        parts = shlex.split(command_line, posix=True)
        if parts and parts[0] in ("python", "python3"):
            parts[0] = sys.executable
        try:
            proc = subprocess.run(
                parts,
                cwd=str(self.workspace_root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
            combined = f"EXIT={proc.returncode}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}".strip()
            return truncate_for_context(combined, self.policy.budget.max_tool_output_chars)
        except Exception as exc:
            return f"ERROR: Command execution failed: {exc}"

    def verify_workspace(self, run_tests: bool = True) -> str:
        report = run_verification(self.workspace_root, run_tests=run_tests)
        return report.compact_summary()

    def tool_schemas(self) -> list[dict[str, Any]]:
        """Tool schemas with explicit Negative-Space 'Do NOT use when...' descriptions."""
        return [
            {
                "name": "list_files",
                "description": (
                    "List files inside the bounded workspace directory. "
                    "Do NOT use when you already know the exact file path — call read_file directly."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {"subdir": {"type": "string", "description": "Optional relative directory, defaults to '.'."}},
                    "required": [],
                },
            },
            {
                "name": "read_file",
                "description": (
                    "Read a bounded line slice (max 200 lines default) of a workspace file. "
                    "Do NOT call on .env, secrets, or paths outside the workspace. Do NOT use to check if a file exists in bulk — use list_files."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Relative file path inside workspace."},
                        "start_line": {"type": "integer", "description": "Optional 1-based start line."},
                        "end_line": {"type": "integer", "description": "Optional 1-based end line."},
                    },
                    "required": ["path"],
                },
            },
            {
                "name": "write_file",
                "description": (
                    "Create a new file or completely replace a small file inside allowed_paths. "
                    "Do NOT use for small edits to existing files — use replace_in_file to save tokens."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Relative path inside active allowed_paths."},
                        "content": {"type": "string", "description": "Full file content (UTF-8)."},
                    },
                    "required": ["path", "content"],
                },
            },
            {
                "name": "replace_in_file",
                "description": (
                    "Apply a surgical exact-match replacement inside an existing file in allowed_paths. "
                    "Do NOT use to create new files — use write_file instead."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Relative path inside active allowed_paths."},
                        "old_text": {"type": "string", "description": "Exact unique snippet to replace."},
                        "new_text": {"type": "string", "description": "Replacement snippet."},
                    },
                    "required": ["path", "old_text", "new_text"],
                },
            },
            {
                "name": "run_sandbox_command",
                "description": (
                    "Execute a bounded, policy-checked shell command inside the workspace. "
                    "Do NOT use for full workspace verification (call verify_workspace) or file reading/editing (call read_file/replace_in_file)."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {"command_line": {"type": "string", "description": "Safe command line to execute."}},
                    "required": ["command_line"],
                },
            },
            {
                "name": "verify_workspace",
                "description": (
                    "Run the 4-gate 0-token verifier (blast_radius, secrets, AST syntax, unit tests). "
                    "Do NOT skip this before finishing; do NOT call before writing any changes."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {"run_tests": {"type": "boolean", "description": "Optional, defaults to true."}},
                    "required": [],
                },
            },
        ]

    def execute_tool(self, name: str, args: dict[str, Any]) -> str:
        if name == "list_files":
            return self.list_files(str(args.get("subdir", ".")))
        if name == "read_file":
            return self.read_file(
                str(args.get("path", "")),
                start_line=int(args.get("start_line", 1)),
                end_line=int(args["end_line"]) if args.get("end_line") is not None else None,
            )
        if name == "write_file":
            return self.write_file(str(args.get("path", "")), str(args.get("content", "")))
        if name == "replace_in_file":
            return self.replace_in_file(
                str(args.get("path", "")),
                str(args.get("old_text", "")),
                str(args.get("new_text", "")),
            )
        if name == "run_sandbox_command":
            return self.run_sandbox_command(str(args.get("command_line", "")))
        if name == "verify_workspace":
            return self.verify_workspace(bool(args.get("run_tests", True)))
        return f"ERROR: Unknown tool '{name}'."
