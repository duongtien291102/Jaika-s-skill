"""Token-saving Auto-Test Generator (0-token AST scaffold + compact Carbon LLM mode) with Spec Lock."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path
from typing import Any

from .backends import GeminiRESTBackend
from .policy import ActiveScope, load_policy, match_glob, save_active_scope
from .router import LLMBackend
from .spec import TaskSpec, load_spec

_FENCE_RE = re.compile(r"^```(?:python|py)?\s*\n(.*?)\n```\s*$", re.DOTALL)


def _sample_literal_for_type(type_str: str) -> str:
    t = type_str.strip().lower()
    if t.startswith("optional[") or "| none" in t or "none |" in t:
        return "None"
    if t == "int":
        return "1"
    if t == "float":
        return "1.0"
    if t == "bool":
        return "True"
    if t == "str":
        return "'sample'"
    if t == "bytes":
        return "b'sample'"
    if t.startswith("list"):
        return "[]"
    if t.startswith("dict"):
        return "{}"
    if t.startswith("set"):
        return "set()"
    if t.startswith("tuple"):
        return "()"
    return "0"


def _unparse_safe(node: ast.AST | None) -> str:
    if node is None:
        return "Any"
    try:
        return ast.unparse(node)
    except Exception:
        return "Any"


def _module_import_path(rel_path: str) -> str:
    p = Path(rel_path)
    parts = list(p.with_suffix("").parts)
    return ".".join(parts)


def extract_target_signatures(workspace_root: Path, allowed_paths: tuple[str, ...]) -> list[dict[str, Any]]:
    """Extract compact AST function signatures only from spec-allowed Python files (0 tokens)."""
    root = workspace_root.resolve()
    excluded_dirs = {".git", "__pycache__", ".venv", "venv", "node_modules", "build", "dist", "specs"}
    signatures: list[dict[str, Any]] = []

    for py_file in sorted(root.rglob("*.py")):
        if any(part in excluded_dirs for part in py_file.parts):
            continue
        rel = py_file.relative_to(root).as_posix()
        if rel.startswith("tests/") or py_file.name.startswith("test_") or py_file.name == "__init__.py":
            continue
        if allowed_paths and not any(match_glob(rel, pat) for pat in allowed_paths):
            continue
        try:
            source = py_file.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(source, filename=rel)
        except (OSError, SyntaxError):
            continue

        mod_path = _module_import_path(rel)
        for node in tree.body:
            if not isinstance(node, ast.FunctionDef):
                continue
            if node.name.startswith("_"):
                continue
            params: list[dict[str, str]] = []
            for arg in list(node.args.posonlyargs) + list(node.args.args) + list(node.args.kwonlyargs):
                if arg.arg in {"self", "cls"}:
                    continue
                params.append({
                    "name": arg.arg,
                    "type": _unparse_safe(arg.annotation),
                })
            doc = (ast.get_docstring(node) or "").splitlines()
            signatures.append({
                "file": rel,
                "module": mod_path,
                "function": node.name,
                "lineno": node.lineno,
                "params": params,
                "returns": _unparse_safe(node.returns),
                "doc": doc[0][:120] if doc else "",
            })
    return signatures


def build_ast_test_code(spec: TaskSpec, signatures: list[dict[str, Any]], prompt: str = "") -> str:
    """Generate a runnable unittest file purely from AST signatures & spec contracts (0 LLM tokens)."""
    safe_class = re.sub(r"[^A-Za-z0-9]", "_", spec.task_id).title().replace("_", "") or "Generated"
    lines: list[str] = [
        f'"""Auto-generated 0-token AST test suite for task {spec.task_id!r}."""',
        "",
        "from __future__ import annotations",
        "",
        "import importlib",
        "import inspect",
        "import unittest",
        "",
    ]
    if prompt:
        lines.append(f"# Goal: {prompt.splitlines()[0][:140]}")
    for req in spec.requires:
        lines.append(f"# Spec requires ({req.target}): {req.expr}")
    for ens in spec.ensures:
        lines.append(f"# Spec ensures ({ens.target}): {ens.expr}")
    lines.append("")
    lines.append(f"class Test{safe_class}Auto(unittest.TestCase):")

    if not signatures:
        lines.extend([
            "    def test_workspace_placeholder(self) -> None:",
            "        self.assertTrue(True)",
            "",
        ])
    else:
        for idx, sig in enumerate(signatures):
            mod = sig["module"]
            fn = sig["function"]
            safe_fn = re.sub(r"[^A-Za-z0-9_]", "_", fn)
            lines.extend([
                f"    def test_{idx}_{safe_fn}_callable_and_signature(self) -> None:",
                f"        mod = importlib.import_module({mod!r})",
                f"        fn = getattr(mod, {fn!r})",
                "        self.assertTrue(callable(fn))",
                "        sig = inspect.signature(fn)",
                f"        self.assertGreaterEqual(len(sig.parameters), {len(sig['params'])})",
                "",
            ])
            if sig["params"] and all(p["type"] != "Any" for p in sig["params"]):
                call_args = ", ".join(f"{p['name']}={_sample_literal_for_type(p['type'])}" for p in sig["params"])
                lines.extend([
                    f"    def test_{idx}_{safe_fn}_smoke_edge_call(self) -> None:",
                    f"        mod = importlib.import_module({mod!r})",
                    f"        fn = getattr(mod, {fn!r})",
                    "        try:",
                    f"            fn({call_args})",
                    "        except (ValueError, TypeError):",
                    "            pass",
                    "",
                ])

    lines.extend([
        'if __name__ == "__main__":',
        "    unittest.main()",
        "",
    ])
    return "\n".join(lines)


def _strip_code_fences(raw: str) -> str:
    text = raw.strip()
    m = _FENCE_RE.match(text)
    if m:
        return m.group(1).strip() + "\n"
    if "```" in text:
        parts = text.split("```")
        for chunk in parts[1::2]:
            cleaned = re.sub(r"^(?:python|py)\s*\n", "", chunk.strip())
            if "unittest" in cleaned or "def test_" in cleaned:
                return cleaned.strip() + "\n"
    return text + "\n"


def _synthesize_with_carbon(
    spec: TaskSpec,
    signatures: list[dict[str, Any]],
    prompt: str,
    backend: LLMBackend,
) -> tuple[str, dict[str, int]]:
    policy = load_policy(spec.workspace_root)
    sig_lines = []
    for s in signatures:
        p_str = ", ".join(f"{p['name']}: {p['type']}" for p in s["params"])
        doc_part = f"  # {s['doc']}" if s["doc"] else ""
        sig_lines.append(f"- {s['module']}.{s['function']}({p_str}) -> {s['returns']}{doc_part}")
    req_lines = [f"- requires {r.target}: {r.expr}" for r in spec.requires]
    ens_lines = [f"- ensures {e.target}: {e.expr}" for e in spec.ensures]

    system_prompt = (
        "You are Carbon, a strict test architect. Output ONLY valid, runnable Python 3 unittest code "
        "(no prose, no explanations). Cover happy path, boundary/edge cases, and negative/invalid inputs. "
        "Do NOT modify production files or perform network/subprocess/filesystem writes."
    )
    user_prompt = (
        f"Task ID: {spec.task_id}\n"
        f"Goal: {prompt or 'Verify allowed target functions thoroughly.'}\n"
        f"Target signatures (compact AST):\n" + ("\n".join(sig_lines) or "- (no functions found)") + "\n"
        + ("Contracts:\n" + "\n".join(req_lines + ens_lines) + "\n" if (req_lines or ens_lines) else "")
        + "Return ONLY Python unittest code."
    )
    resp = backend.generate(
        role="carbon",
        model=policy.budget.carbon_model,
        thinking="medium",
        system_prompt=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
        tools=None,
    )
    code = _strip_code_fences(resp.text)
    # Validate syntax with 0 tokens before accepting.
    ast.parse(code, filename=f"test_gen_{spec.task_id}.py")
    usage = {
        "carbon_input_tokens": int(resp.input_tokens),
        "carbon_output_tokens": int(resp.output_tokens),
        "carbon_total_tokens": int(resp.input_tokens + resp.output_tokens),
    }
    return code, usage


def _lock_test_in_spec(workspace_root: Path, spec_id: str, rel_test_path: str) -> TaskSpec:
    """Append generated test file to spec.test_files + spec.forbidden_files and lock active_scope."""
    spec_path = workspace_root / "specs" / f"{spec_id}.json"
    raw = json.loads(spec_path.read_text(encoding="utf-8-sig"))

    test_files = list(raw.get("test_files") or [])
    if rel_test_path not in test_files:
        test_files.append(rel_test_path)
    raw["test_files"] = test_files

    forbidden = list(raw.get("forbidden_files") or [])
    if rel_test_path not in forbidden:
        forbidden.append(rel_test_path)
    raw["forbidden_files"] = forbidden

    spec_path.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
    updated_spec = load_spec(spec_path, workspace_root)

    save_active_scope(workspace_root, ActiveScope.from_spec(updated_spec))
    return updated_spec


def generate_spec_tests(
    *,
    spec_id: str,
    workspace_root: Path,
    mode: str = "ast",
    prompt: str = "",
    lock_spec: bool = True,
    output_rel: str | None = None,
    backend: LLMBackend | None = None,
) -> dict[str, Any]:
    """Generate unit tests for a spec (0-token AST mode or compact Carbon mode) and optionally lock the spec."""
    root = workspace_root.resolve()
    spec_path = root / "specs" / f"{spec_id}.json"
    spec = load_spec(spec_path, root)
    signatures = extract_target_signatures(root, spec.allowed_paths)

    safe_id = re.sub(r"[^A-Za-z0-9_]", "_", spec.task_id)
    rel_test = output_rel or f"tests/test_gen_{safe_id}.py"
    target_path = (root / rel_test).resolve()
    if not target_path.is_relative_to(root):
        raise ValueError(f"Output test path escapes workspace: {rel_test}")

    used_mode = mode.strip().lower()
    tokens_used = {"carbon_input_tokens": 0, "carbon_output_tokens": 0, "carbon_total_tokens": 0}
    warning = ""

    if used_mode == "carbon":
        try:
            live_backend = backend or GeminiRESTBackend()
            code, tokens_used = _synthesize_with_carbon(spec, signatures, prompt, live_backend)
        except Exception as exc:
            # Graceful fallback to 0-token AST scaffold so workflow never hard-blocks when offline/no key.
            warning = f"Carbon generation unavailable ({exc}); fell back to 0-token AST scaffold."
            code = build_ast_test_code(spec, signatures, prompt=prompt)
            used_mode = "ast_fallback"
    else:
        used_mode = "ast"
        code = build_ast_test_code(spec, signatures, prompt=prompt)

    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(code, encoding="utf-8")

    spec_hash = spec.spec_hash
    if lock_spec:
        updated = _lock_test_in_spec(root, spec.task_id, rel_test)
        spec_hash = updated.spec_hash

    return {
        "ok": True,
        "task_id": spec.task_id,
        "mode": used_mode,
        "test_file": rel_test,
        "functions_covered": [f"{s['module']}.{s['function']}" for s in signatures],
        "spec_locked": bool(lock_spec),
        "spec_hash": spec_hash,
        "tokens_used": tokens_used,
        "warning": warning,
        "code_preview": code[:1200],
    }
