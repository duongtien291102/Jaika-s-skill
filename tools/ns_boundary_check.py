#!/usr/bin/env python3
"""CLI validator checking MCP tool schemas and SKILL.md files for Negative Space boundaries."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

NEGATIVE_CLAUSE_PATTERNS = (
    r"\bdo not\b",
    r"\bdon't\b",
    r"\bnever\b",
    r"\bmust not\b",
    r"\bforbid(?:den|s)?\b",
    r"\bexplicitly does not\b",
    r"\bexclude[sd]?\b",
    r"\bkh[oô]ng\b",
    r"\bc[aấ]m\b",
)

NEGATIVE_RE = re.compile("|".join(NEGATIVE_CLAUSE_PATTERNS), re.IGNORECASE)
OPTIONAL_HINT_RE = re.compile(r"\b(optional|defaults?\s+to|t[uù]y\s+ch[oọ]n|m[aặ]c\s+[đd][iị]nh)\b", re.IGNORECASE)


def _configure_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def _extract_tools(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        if "tools" in payload and isinstance(payload["tools"], list):
            return [item for item in payload["tools"] if isinstance(item, dict)]
        return [payload]
    return []


def check_tool_schemas(payload: Any) -> list[str]:
    """Return a list of violation strings for tool/MCP schemas missing Negative Space."""
    tools = _extract_tools(payload)
    if not tools:
        return ["No tool definitions found in JSON payload."]

    violations: list[str] = []
    for idx, tool in enumerate(tools):
        name = str(tool.get("name") or f"tool[{idx}]")
        desc = str(tool.get("description") or "").strip()
        if not desc:
            violations.append(f"[{name}] Missing 'description' field.")
        elif not NEGATIVE_RE.search(desc):
            violations.append(
                f"[{name}] Description lacks negative disambiguation (e.g., 'Do NOT use when...')."
            )

        params = tool.get("parameters") or tool.get("inputSchema") or {}
        if isinstance(params, dict):
            props = params.get("properties") or {}
            required = set(params.get("required") or [])
            if isinstance(props, dict):
                for param_name, spec in props.items():
                    if not isinstance(spec, dict):
                        continue
                    p_desc = str(spec.get("description") or "")
                    if param_name in required and OPTIONAL_HINT_RE.search(p_desc):
                        violations.append(
                            f"[{name}.{param_name}] Marked 'required' even though description says optional/default."
                        )
    return violations


def check_skill_markdown(text: str, label: str = "SKILL.md") -> list[str]:
    """Validate that a SKILL.md or spec document defines explicit negative boundaries."""
    violations: list[str] = []
    stripped = text.strip()
    if not stripped:
        return [f"[{label}] Document is empty."]

    frontmatter = ""
    body = stripped
    if stripped.startswith("---"):
        parts = stripped.split("---", 2)
        if len(parts) == 3:
            frontmatter = parts[1]
            body = parts[2]
        else:
            violations.append(f"[{label}] Unclosed YAML frontmatter delimiter '---'.")

    if frontmatter:
        desc_match = re.search(r"description\s*:(.*?)(?=\n[a-zA-Z_-]+\s*:|\Z)", frontmatter, re.DOTALL)
        if not desc_match:
            violations.append(f"[{label}] Frontmatter is missing 'description'.")
        else:
            fm_desc = desc_match.group(1)
            if not NEGATIVE_RE.search(fm_desc):
                violations.append(
                    f"[{label}] Frontmatter 'description' should include when NOT to trigger (negative space)."
                )

    negative_hits = len(NEGATIVE_RE.findall(body))
    if negative_hits < 2:
        violations.append(
            f"[{label}] Body contains fewer than 2 explicit negative boundary rules (found {negative_hits})."
        )
    return violations


def main(argv: list[str] | None = None) -> int:
    _configure_utf8()
    parser = argparse.ArgumentParser(
        prog="ns-boundary-check",
        description="Kiểm tra ranh giới Negative Space trong MCP tool schema (JSON) và SKILL.md.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_tools = sub.add_parser("check-tools", help="Kiểm tra file JSON định nghĩa tool/MCP.")
    p_tools.add_argument("json_file", type=Path, help="Đường dẫn tới file JSON.")

    p_skill = sub.add_parser("check-skill", help="Kiểm tra file Markdown SKILL.md / spec.")
    p_skill.add_argument("markdown_file", type=Path, help="Đường dẫn tới file Markdown.")

    args = parser.parse_args(argv)
    if args.command == "check-tools":
        if not args.json_file.is_file():
            print(f"ERROR: File not found: {args.json_file}", file=sys.stderr)
            return 2
        payload = json.loads(args.json_file.read_text(encoding="utf-8"))
        violations = check_tool_schemas(payload)
        target = str(args.json_file)
    else:
        if not args.markdown_file.is_file():
            print(f"ERROR: File not found: {args.markdown_file}", file=sys.stderr)
            return 2
        content = args.markdown_file.read_text(encoding="utf-8")
        violations = check_skill_markdown(content, label=args.markdown_file.name)
        target = str(args.markdown_file)

    if violations:
        print(f"FAIL ({target}): {len(violations)} negative-space violation(s):")
        for item in violations:
            print(f"  - {item}")
        return 1

    print(f"PASS ({target}): Explicit negative-space boundaries verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
