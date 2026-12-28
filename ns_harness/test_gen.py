"""Token-saving Auto-Test Generator (0-token AST scaffold + compact Carbon LLM mode) with Spec Lock."""

from __future__ import annotations

import ast
import json
import os
import posixpath
import re
import shutil
import socket
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .backends import GeminiRESTBackend
from .policy import ActiveScope, load_policy, match_glob, save_active_scope
from .router import LLMBackend
from .spec import TaskSpec, load_spec

_FENCE_RE = re.compile(r"^```(?:python|py|typescript|ts|javascript|js|tsx|jsx)?\s*\n(.*?)\n```\s*$", re.DOTALL | re.IGNORECASE)
_SAFE_ENV_KEYS = frozenset({
    "PATH", "HOME", "USERPROFILE", "TEMP", "TMP", "TMPDIR",
    "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "APPDATA", "LOCALAPPDATA",
    "COMSPEC", "PATHEXT",
})
_JS_EXCLUDED_DIRS = frozenset({
    ".git", "node_modules", "__tests__", "tests", "__mocks__", "__snapshots__",
    "build", "dist", "coverage", "specs", "__autotest__",
})
_JS_TEST_NAME_RE = re.compile(r"\.(?:test|spec)\.[cm]?[jt]sx?$|\.d\.ts$", re.IGNORECASE)
_JS_EXPORT_NAMES_RE = re.compile(r"export\s*\{([^}]+)\}")
_JS_EXPORT_FN_RE = re.compile(
    r"^(?:export\s+(?:default\s+)?(?:async\s+)?function\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*\(([^)]*)\)\s*(?::\s*([^{\n;]+?))?\s*\{|"
    r"export\s+const\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*(?:async\s*)?\(([^)]*)\)\s*(?::\s*([^=\n]+?))?\s*=>|"
    r"function\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*\(([^)]*)\)\s*(?::\s*([^{\n;]+?))?\s*\{)",
    re.MULTILINE,
)
_TRIVIAL_EXPECT_RE = re.compile(
    r"expect\(\s*(?:true|false|1|\"\"|'')\s*\)\s*\.\s*toBe\(\s*(?:true|false|1|\"\"|'')\s*\)",
    re.IGNORECASE,
)
_JS_SKIP_RE = re.compile(r"\b(?:test|it|describe)\s*\.\s*skip\s*\(|expect\s*\.\s*assertions\s*\(\s*0\s*\)")

JS_TEST_SYSTEM_PROMPT = (
    "You are Carbon, a strict JavaScript/TypeScript test architect. "
    "Output ONLY valid runnable Jest or Vitest test code (no prose, no explanations). "
    "Do NOT emit test.skip/it.skip, trivial expect(true).toBe(true), or network/filesystem writes."
)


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


def _build_node_check_env() -> dict[str, str]:
    return {k: os.environ[k] for k in _SAFE_ENV_KEYS if k in os.environ}


def _parse_js_params(raw_params: str) -> list[dict[str, str]]:
    params: list[dict[str, str]] = []
    if not raw_params.strip():
        return params
    depth = 0
    buf: list[str] = []
    parts: list[str] = []
    for ch in raw_params:
        if ch in "(<{[":
            depth += 1
        elif ch in ")>}]":
            depth = max(0, depth - 1)
        if ch == "," and depth == 0:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    if buf:
        parts.append("".join(buf))

    for part in parts:
        cleaned = part.strip()
        if not cleaned:
            continue
        cleaned = re.sub(r"^\.\.\.", "", cleaned).strip()
        # Strip default value after '=' at top level
        if "=" in cleaned:
            cleaned = cleaned.split("=", 1)[0].strip()
        if ":" in cleaned:
            name, type_str = cleaned.split(":", 1)
            name = name.rstrip("?").strip()
            type_str = type_str.strip() or "any"
        else:
            name = cleaned.rstrip("?").strip()
            type_str = "any"
        if re.fullmatch(r"[A-Za-z_$][A-Za-z0-9_$]*", name):
            params.append({"name": name, "type": type_str})
    return params


def _extract_jsdoc_line(source: str, match_start: int) -> str:
    prefix = source[:match_start].rstrip()
    m = re.search(r"/\*\*([\s\S]*?)\*/\s*$", prefix)
    if not m:
        return ""
    for line in m.group(1).splitlines():
        cleaned = line.strip().lstrip("*").strip()
        if cleaned and not cleaned.startswith("@"):
            return cleaned[:120]
    return ""


def _extract_js_ts_signatures(root: Path, allowed_paths: tuple[str, ...]) -> list[dict[str, Any]]:
    signatures: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    candidates: list[Path] = []
    for ext in ("*.ts", "*.tsx", "*.js", "*.jsx"):
        candidates.extend(root.rglob(ext))

    for src_file in sorted(set(candidates)):
        if any(part in _JS_EXCLUDED_DIRS for part in src_file.parts):
            continue
        if _JS_TEST_NAME_RE.search(src_file.name):
            continue
        rel = src_file.relative_to(root).as_posix()
        if allowed_paths and not any(match_glob(rel, pat) for pat in allowed_paths):
            continue
        try:
            source = src_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        re_exported: set[str] = set()
        for em in _JS_EXPORT_NAMES_RE.finditer(source):
            for item in em.group(1).split(","):
                name = item.strip().split(" as ")[0].strip()
                if name:
                    re_exported.add(name)

        mod_path = _module_import_path(rel)
        for m in _JS_EXPORT_FN_RE.finditer(source):
            if m.group(1):
                fn_name, raw_params, raw_ret = m.group(1), m.group(2), m.group(3)
            elif m.group(4):
                fn_name, raw_params, raw_ret = m.group(4), m.group(5), m.group(6)
            else:
                fn_name, raw_params, raw_ret = m.group(7), m.group(8), m.group(9)
                if fn_name not in re_exported:
                    continue
            if fn_name.startswith("_"):
                continue
            key = (rel, fn_name)
            if key in seen:
                continue
            seen.add(key)
            lineno = source.count("\n", 0, m.start()) + 1
            ret_str = (raw_ret or "any").strip() or "any"
            signatures.append({
                "file": rel,
                "module": mod_path,
                "function": fn_name,
                "lineno": lineno,
                "params": _parse_js_params(raw_params or ""),
                "returns": ret_str,
                "doc": _extract_jsdoc_line(source, m.start()),
            })
    return signatures


_GO_FN_RE = re.compile(
    r"^func\s+([A-Z][A-Za-z0-9_]*)\s*\(([^)]*)\)\s*([^{\n]*?)\s*\{",
    re.MULTILINE,
)
_CS_METHOD_RE = re.compile(
    r"^\s*public\s+(static\s+)?(?:async\s+)?([A-Za-z0-9_<>\[\],\?\.\s]+?)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)\s*(?:\{|=>)",
    re.MULTILINE,
)
_CS_EXCLUDED_TEST_RE = re.compile(r"(?:Tests?|UnitTest\d*)\.cs$", re.IGNORECASE)


def _go_zero_value(type_str: str) -> str:
    t = type_str.strip()
    if t in ("int", "int8", "int16", "int32", "int64", "uint", "uint8", "uint16", "uint32", "uint64", "float32", "float64", "byte", "rune"):
        return "0"
    if t == "string":
        return '""'
    if t == "bool":
        return "false"
    if t.startswith(("*", "[]", "map[", "chan ", "func(")) or t in ("any", "interface{}", "error"):
        return "nil"
    return f"{t}{{}}"


def _parse_go_params(raw: str) -> list[dict[str, str]]:
    raw = raw.strip()
    if not raw:
        return []
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    parsed: list[tuple[str, str]] = []
    for p in parts:
        toks = p.split()
        if len(toks) == 1:
            parsed.append((toks[0], ""))
        else:
            parsed.append((toks[0], " ".join(toks[1:])))
    # Back-propagate shared Go parameter types: "a, b int" -> a:int, b:int
    last_type = ""
    for i in range(len(parsed) - 1, -1, -1):
        name, t = parsed[i]
        if t:
            last_type = t
        else:
            parsed[i] = (name, last_type or "any")
    return [{"name": n, "type": t or "any"} for n, t in parsed]


def _extract_go_signatures(root: Path, allowed_paths: tuple[str, ...]) -> list[dict[str, Any]]:
    excluded = {".git", "vendor", "node_modules", "build", "dist", "specs"}
    signatures: list[dict[str, Any]] = []
    for go_file in sorted(root.rglob("*.go")):
        if any(part in excluded or part.startswith(".") for part in go_file.parts):
            continue
        if go_file.name.endswith("_test.go"):
            continue
        rel = go_file.relative_to(root).as_posix()
        if allowed_paths and not any(match_glob(rel, pat) for pat in allowed_paths):
            continue
        try:
            source = go_file.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        pkg_m = re.search(r"^\s*package\s+([A-Za-z_][A-Za-z0-9_]*)", source, re.MULTILINE)
        pkg_name = pkg_m.group(1) if pkg_m else "main"
        for m in _GO_FN_RE.finditer(source):
            fn_name, raw_params, raw_ret = m.group(1), m.group(2), m.group(3)
            if fn_name in ("main", "init"):
                continue
            lineno = source.count("\n", 0, m.start()) + 1
            signatures.append({
                "file": rel,
                "module": pkg_name,
                "function": fn_name,
                "lineno": lineno,
                "params": _parse_go_params(raw_params),
                "returns": raw_ret.strip() or "void",
                "doc": "",
            })
    return signatures


def build_ast_test_code_go(signatures: list[dict[str, Any]], package_name: str = "main") -> str:
    """Generate runnable 0-token Go smoke tests in the same package."""
    lines = [f"package {package_name}", "", 'import "testing"', ""]
    if not signatures:
        lines.extend(["func TestSmokePlaceholder(t *testing.T) {}", ""])
        return "\n".join(lines)
    for sig in signatures:
        fn = sig["function"]
        defaults = ", ".join(_go_zero_value(p.get("type", "any")) for p in sig.get("params") or [])
        ret = (sig.get("returns") or "").strip()
        call = f"{fn}({defaults})"
        lines.append(f"func TestAuto_{fn}(t *testing.T) {{")
        if ret and ret != "void":
            if ret.startswith("(") and ret.endswith(")"):
                ret_count = len([x for x in ret[1:-1].split(",") if x.strip()])
                lhs = ", ".join("_" for _ in range(max(1, ret_count)))
                lines.append(f"\t{lhs} = {call}")
            else:
                lines.append(f"\t_ = {call}")
        else:
            lines.append(f"\t{call}")
        lines.append("}")
        lines.append("")
    return "\n".join(lines)


def _cs_default_value(type_str: str) -> str:
    t = type_str.strip()
    if t in ("int", "long", "short", "byte", "decimal", "double", "float"):
        return "0"
    if t == "string":
        return '""'
    if t == "bool":
        return "false"
    return f"default({t})"


def _parse_cs_params(raw: str) -> list[dict[str, str]]:
    raw = raw.strip()
    if not raw:
        return []
    params: list[dict[str, str]] = []
    for part in raw.split(","):
        cleaned = part.strip()
        if "=" in cleaned:
            cleaned = cleaned.split("=", 1)[0].strip()
        toks = cleaned.split()
        if len(toks) >= 2:
            params.append({"name": toks[-1], "type": " ".join(toks[:-1])})
    return params


def _detect_dotnet_test_framework(root: Path) -> str:
    for csproj in sorted(root.rglob("*.csproj")):
        try:
            xml = csproj.read_text(encoding="utf-8-sig", errors="replace").lower()
        except OSError:
            continue
        if "nunit" in xml:
            return "nunit"
        if "xunit" in xml:
            return "xunit"
    return "xunit"


def _extract_dotnet_signatures(root: Path, allowed_paths: tuple[str, ...]) -> list[dict[str, Any]]:
    excluded = {".git", "obj", "bin", "node_modules", "specs"}
    signatures: list[dict[str, Any]] = []
    for cs_file in sorted(root.rglob("*.cs")):
        if any(part in excluded or part.startswith(".") for part in cs_file.parts):
            continue
        if _CS_EXCLUDED_TEST_RE.search(cs_file.name):
            continue
        rel = cs_file.relative_to(root).as_posix()
        if allowed_paths and not any(match_glob(rel, pat) for pat in allowed_paths):
            continue
        try:
            source = cs_file.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        ns_m = re.search(r"^\s*namespace\s+([A-Za-z_][A-Za-z0-9_\.]*)", source, re.MULTILINE)
        namespace = ns_m.group(1) if ns_m else "Demo"
        cls_m = re.search(r"\bclass\s+([A-Za-z_][A-Za-z0-9_]*)", source)
        class_name = cls_m.group(1) if cls_m else cs_file.stem
        for m in _CS_METHOD_RE.finditer(source):
            is_static = bool(m.group(1))
            ret_type = m.group(2).strip()
            method_name = m.group(3)
            raw_params = m.group(4)
            # Skip constructors and property-like keywords.
            if method_name == class_name or ret_type in ("class", "struct", "interface", "enum", "record"):
                continue
            lineno = source.count("\n", 0, m.start()) + 1
            signatures.append({
                "file": rel,
                "module": namespace,
                "class": class_name,
                "is_static": is_static,
                "function": method_name,
                "lineno": lineno,
                "params": _parse_cs_params(raw_params),
                "returns": ret_type,
                "doc": "",
            })
    return signatures


def build_ast_test_code_dotnet(
    signatures: list[dict[str, Any]],
    namespace: str = "Demo",
    *,
    framework: str = "xunit",
) -> str:
    """Generate runnable 0-token xUnit or NUnit C# smoke tests."""
    is_nunit = framework.strip().lower() == "nunit"
    using_line = "using NUnit.Framework;" if is_nunit else "using Xunit;"
    attr = "[Test]" if is_nunit else "[Fact]"
    assert_ok = "Assert.Pass();" if is_nunit else "Assert.True(true);"
    lines = [
        using_line,
        "",
        f"namespace {namespace};",
        "",
        "public class AutoGeneratedTests",
        "{",
    ]
    if not signatures:
        lines.extend([
            f"    {attr}",
            "    public void SmokePlaceholder()",
            "    {",
            f"        {assert_ok}",
            "    }",
        ])
    else:
        for idx, sig in enumerate(signatures):
            cls_name = sig.get("class") or "Program"
            method = sig["function"]
            is_static = bool(sig.get("is_static", False))
            defaults = ", ".join(_cs_default_value(p.get("type", "object")) for p in sig.get("params") or [])
            ret = (sig.get("returns") or "void").strip()
            target = cls_name if is_static else f"new {cls_name}()"
            lines.extend([
                f"    {attr}",
                f"    public void Test_{idx}_{method}()",
                "    {",
            ])
            if ret == "void":
                lines.append(f"        {target}.{method}({defaults});")
            else:
                lines.append(f"        var _ = {target}.{method}({defaults});")
            lines.extend([
                f"        {assert_ok}",
                "    }",
                "",
            ])
    lines.append("}")
    return "\n".join(lines) + "\n"


def extract_target_signatures(
    workspace_root: Path,
    allowed_paths: tuple[str, ...] | list[str],
    language: str = "python",
) -> list[dict[str, Any]]:
    """Extract compact function signatures from spec-allowed Python, JS/TS, Go, or .NET files (0 tokens)."""
    root = workspace_root.resolve()
    allowed_tuple = tuple(allowed_paths)
    lang = language.strip().lower()
    if lang in ("js", "ts"):
        return _extract_js_ts_signatures(root, allowed_tuple)
    if lang == "go":
        return _extract_go_signatures(root, allowed_tuple)
    if lang in ("dotnet", "cs", "csharp"):
        return _extract_dotnet_signatures(root, allowed_tuple)

    excluded_dirs = {".git", "__pycache__", ".venv", "venv", "node_modules", "build", "dist", "specs"}
    signatures: list[dict[str, Any]] = []

    for py_file in sorted(root.rglob("*.py")):
        if any(part in excluded_dirs for part in py_file.parts):
            continue
        rel = py_file.relative_to(root).as_posix()
        if rel.startswith("tests/") or py_file.name.startswith("test_") or py_file.name == "__init__.py":
            continue
        if allowed_tuple and not any(match_glob(rel, pat) for pat in allowed_tuple):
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


def _relative_js_import(test_file_rel: str, target_file_rel: str) -> str:
    test_dir = posixpath.dirname(test_file_rel) or "."
    rel = posixpath.relpath(target_file_rel, start=test_dir)
    rel_no_ext = re.sub(r"\.[cm]?[jt]sx?$", "", rel)
    if not rel_no_ext.startswith("."):
        rel_no_ext = "./" + rel_no_ext
    return rel_no_ext


def build_ast_test_code_js(
    signatures: list[dict[str, Any]],
    framework: str = "jest",
    *,
    test_file_rel: str = "__autotest__/generated.test.ts",
    limit: int = 10,
) -> str:
    """Generate a runnable 0-token Jest/Vitest scaffold from extracted JS/TS signatures."""
    lines: list[str] = []
    if framework == "vitest":
        lines.append('import { describe, it, expect } from "vitest";')
        lines.append("")

    selected = signatures[:limit]
    by_file: dict[str, list[dict[str, Any]]] = {}
    for sig in selected:
        by_file.setdefault(sig["file"], []).append(sig)

    for rel_file, fns in by_file.items():
        imp_path = _relative_js_import(test_file_rel, rel_file)
        names = ", ".join(s["function"] for s in fns)
        lines.append(f'import {{ {names} }} from "{imp_path}";')

    if by_file:
        lines.append("")
    lines.append(f'describe("Auto-generated scaffold ({framework})", () => {{')
    if not selected:
        lines.append('  it("loads scaffold cleanly", () => {')
        lines.append("    expect(typeof describe).toBe(\"function\");")
        lines.append("  });")
    else:
        for sig in selected:
            fn = sig["function"]
            arg_count = len(sig.get("params") or [])
            boundary_args = ", ".join(["0" if i == 0 else "null" for i in range(arg_count)])
            lines.append(f'  it("{fn} is callable with boundary inputs", () => {{')
            lines.append(f'    expect(typeof {fn}).toBe("function");')
            lines.append(f"    try {{ ({fn} as any)({boundary_args}); }} catch {{ /* boundary input rejected */ }}")
            lines.append("  });")
    lines.append("});")
    return "\n".join(lines) + "\n"


def is_trivial_js_test(test_code: str) -> bool:
    """Reject empty/trivial/skipped JS/TS tests before saving or locking spec."""
    if not test_code or "expect(" not in test_code:
        return True
    if _JS_SKIP_RE.search(test_code):
        return True
    expect_calls = re.findall(r"expect\([^)]*\)\s*\.\s*[A-Za-z0-9_]+\([^)]*\)", test_code)
    if expect_calls and all(_TRIVIAL_EXPECT_RE.fullmatch(call.strip()) for call in expect_calls):
        return True
    return False


def build_js_test_prompt(signatures: list[dict[str, Any]], framework: str, source_files: list[str]) -> str:
    sig_lines = [
        f"- {s['file']}: {s['function']}("
        + ", ".join(f"{p['name']}: {p['type']}" for p in s.get("params") or [])
        + f") -> {s.get('returns', 'any')}"
        for s in signatures
    ]
    return (
        f"Framework: {framework}\n"
        f"Source files: {', '.join(source_files)}\n"
        "Target exported functions:\n"
        + ("\n".join(sig_lines) or "- (none)")
        + "\nReturn ONLY runnable test code."
    )


def _synthesize_js_with_carbon(
    signatures: list[dict[str, Any]],
    framework: str,
    source_files: list[str],
    backend: LLMBackend,
    policy: Any,
    *,
    suffix: str = ".ts",
) -> tuple[str, str]:
    """Synthesize JS/TS tests via Carbon LLM with syntax check & quality gate."""
    try:
        response = backend.generate(
            role="carbon",
            model=policy.budget.carbon_model,
            thinking="medium",
            system_prompt=JS_TEST_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": build_js_test_prompt(signatures, framework, source_files)}],
            tools=None,
        )
    except Exception:
        return "", "llm_error"

    code = _strip_code_fences(response.text)
    if is_trivial_js_test(code):
        return "", "trivial_test"

    node_bin = shutil.which("node")
    if node_bin:
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", suffix=suffix, encoding="utf-8", delete=False) as tf:
                tf.write(code)
                tmp_path = Path(tf.name)
            proc = subprocess.run(
                [node_bin, "--check", str(tmp_path)],
                env=_build_node_check_env(),
                capture_output=True,
                text=True,
                timeout=5,
            )
            if proc.returncode != 0:
                return "", "syntax_error"
        except (OSError, subprocess.SubprocessError):
            return "", "syntax_error"
        finally:
            if tmp_path is not None and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass

    return code, "ok"


def run_generated_js_tests(
    *,
    workspace_root: Path,
    test_file_rel: str,
    rattel_url: str = "http://127.0.0.1:8765",
    timeout_s: int = 120,
) -> dict[str, Any]:
    """Execute generated JS/TS tests via rattel_be SSE endpoint (never raw subprocess)."""
    root = workspace_root.resolve()
    test_path = (root / test_file_rel).resolve()
    if not test_path.is_file():
        raise FileNotFoundError(f"Generated test file not found: {test_path}")

    base = rattel_url.rstrip("/")
    req = urllib.request.Request(
        f"{base}/api/project-inspect-stream",
        data=json.dumps({"folder": str(root), "run_tests": True, "run_fuzz": False}).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Requested-With": "fetch"},
        method="POST",
    )
    job_id: str | None = None
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            event = "message"
            data_lines: list[str] = []
            for raw_line in resp:
                line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
                if line.startswith("event:"):
                    event = line[6:].strip()
                elif line.startswith("data:"):
                    data_lines.append(line[5:].strip())
                elif line == "":
                    if data_lines:
                        try:
                            payload = json.loads("".join(data_lines))
                        except json.JSONDecodeError:
                            payload = {}
                        if event == "started":
                            job_id = str(payload.get("job_id") or "") or None
                        elif event == "done":
                            report = payload.get("report") or {}
                            items = report.get("items") or []
                            for item in items:
                                if item.get("scope") == "command":
                                    tr = item.get("test_result")
                                    if isinstance(tr, dict):
                                        return tr
                                    return {"parsed_ok": False, "raw_tail": str(item.get("detail") or "")}
                            return {"parsed_ok": False, "raw_tail": ""}
                    event = "message"
                    data_lines = []
        return {"parsed_ok": False, "raw_tail": ""}
    except (TimeoutError, socket.timeout):
        if job_id:
            try:
                cancel_req = urllib.request.Request(
                    f"{base}/api/cancel",
                    data=json.dumps({"job_id": job_id}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-Requested-With": "fetch"},
                    method="POST",
                )
                with urllib.request.urlopen(cancel_req, timeout=5):
                    pass
            except OSError:
                pass
        return {"parsed_ok": False, "reason": "timeout"}
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (TimeoutError, socket.timeout)):
            if job_id:
                try:
                    cancel_req = urllib.request.Request(
                        f"{base}/api/cancel",
                        data=json.dumps({"job_id": job_id}).encode("utf-8"),
                        headers={"Content-Type": "application/json", "X-Requested-With": "fetch"},
                        method="POST",
                    )
                    with urllib.request.urlopen(cancel_req, timeout=5):
                        pass
                except OSError:
                    pass
            return {"parsed_ok": False, "reason": "timeout"}
        return {"parsed_ok": False, "reason": str(exc)}


_TEST_PATTERN_CACHE: dict[tuple[str, str], dict[str, Any]] = {}


def _detect_js_test_patterns_local(root: Path, runner: str) -> dict[str, Any]:
    """Detect JS/TS test directory & suffix from project config (no cross-repo dependency required)."""
    key = (str(root.resolve()), runner)
    if key in _TEST_PATTERN_CACHE:
        return _TEST_PATTERN_CACHE[key]

    try:
        from rattel_verify.stack_detector import detect_test_file_patterns as _ext_detect  # type: ignore[import-not-found]
        pats = _ext_detect(root, runner)
        _TEST_PATTERN_CACHE[key] = pats
        return pats
    except ImportError:
        pass

    result: dict[str, Any] = {
        "test_dir": "__tests__",
        "file_suffix": ".test.ts",
        "test_match": None,
        "test_regex": None,
        "source": "default",
    }

    def _infer_dir(patterns: list[str] | None) -> str | None:
        if not patterns:
            return None
        for pat in patterns:
            norm = pat.replace("\\", "/").lstrip("./")
            for part in norm.split("/"):
                if part and part not in ("**", "*") and not any(ch in part for ch in ("*", "?", "(", "[", ".")):
                    return part
        return None

    for cfg_name in ("jest.config.js", "jest.config.ts", "jest.config.mjs", "jest.config.cjs", "jest.config.json"):
        cfg_path = root / cfg_name
        if not cfg_path.is_file():
            continue
        try:
            raw = cfg_path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        tm: list[str] | None = None
        if cfg_name.endswith(".json"):
            try:
                data = json.loads(raw)
                tm = data.get("testMatch") if isinstance(data.get("testMatch"), list) else None
            except json.JSONDecodeError:
                tm = None
        else:
            m = re.search(r"testMatch\s*:\s*\[([^\]]*)\]", raw, re.DOTALL)
            if m:
                tm = re.findall(r"""["']([^"']+)["']""", m.group(1)) or None
        if tm:
            result = {
                "test_dir": _infer_dir(tm) or "__tests__",
                "file_suffix": ".spec.ts" if any(".spec." in p for p in tm) and not any(".test." in p for p in tm) else ".test.ts",
                "test_match": tm,
                "test_regex": None,
                "source": "jest_config",
            }
            _TEST_PATTERN_CACHE[key] = result
            return result

    pkg_path = root / "package.json"
    if pkg_path.is_file():
        try:
            pkg = json.loads(pkg_path.read_text(encoding="utf-8-sig", errors="replace"))
            jest_sec = pkg.get("jest") if isinstance(pkg, dict) else None
            tm = jest_sec.get("testMatch") if isinstance(jest_sec, dict) and isinstance(jest_sec.get("testMatch"), list) else None
            if tm:
                result = {
                    "test_dir": _infer_dir(tm) or "__tests__",
                    "file_suffix": ".test.ts",
                    "test_match": tm,
                    "test_regex": None,
                    "source": "package_json",
                }
        except (OSError, json.JSONDecodeError):
            pass

    _TEST_PATTERN_CACHE[key] = result
    return result


def _pick_js_test_file_path(root: Path, patterns: dict[str, Any], spec_id: str, lang: str) -> str:
    safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", spec_id) or "generated"
    suffix = str(patterns.get("file_suffix") or (".test.js" if lang == "js" else ".test.ts"))
    if lang == "js" and suffix.endswith(".ts"):
        suffix = suffix[:-3] + ".js"
    test_dir = str(patterns.get("test_dir") or "__tests__").replace("\\", "/").strip("/")
    return f"{test_dir}/{safe_id}{suffix}"


def has_behavior_assertion(code, signatures):
    """A structural filter only. An independent oracle still needs review."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return False
    names = {item["function"] for item in signatures}
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.FunctionDef) or not fn.name.startswith("test"):
            continue
        for stmt in fn.body:
            if not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Call):
                continue
            call = stmt.value
            if not isinstance(call.func, ast.Attribute) or call.func.attr != "assertEqual" or len(call.args) != 2:
                continue
            actual, expected = call.args
            if isinstance(actual, ast.Call) and isinstance(actual.func, ast.Name) and actual.func.id in names and isinstance(expected, ast.Constant):
                return True
    return False


def generate_spec_tests(
    *,
    spec_id: str,
    workspace_root: Path,
    mode: str = "ast",
    prompt: str = "",
    lock_spec: bool = True,
    output_rel: str | None = None,
    backend: LLMBackend | None = None,
    language: str = "python",
    framework: str | None = None,
) -> dict[str, Any]:
    """Generate unit tests for a spec (Python or JS/TS; 0-token AST or Carbon LLM) and optionally lock the spec."""
    root = workspace_root.resolve()
    spec_path = root / "specs" / f"{spec_id}.json"
    spec = load_spec(spec_path, root)
    lang = language.strip().lower()
    signatures = extract_target_signatures(root, spec.allowed_paths, language=lang)

    safe_id = re.sub(r"[^A-Za-z0-9_]", "_", spec.task_id)
    if lang in ("js", "ts"):
        eff_fw_for_path = (framework or "jest").strip().lower()
        if output_rel:
            rel_test = output_rel
        else:
            patterns = _detect_js_test_patterns_local(root, eff_fw_for_path)
            rel_test = _pick_js_test_file_path(root, patterns, safe_id, lang)
    elif lang == "go":
        if output_rel:
            rel_test = output_rel
        elif signatures:
            src_dir = posixpath.dirname(signatures[0]["file"])
            rel_test = f"{src_dir}/{safe_id}_test.go" if src_dir else f"{safe_id}_test.go"
        else:
            rel_test = f"{safe_id}_test.go"
    elif lang in ("dotnet", "cs", "csharp"):
        if output_rel:
            rel_test = output_rel
        elif signatures:
            src_dir = posixpath.dirname(signatures[0]["file"])
            rel_test = f"{src_dir}/{safe_id}AutoTests.cs" if src_dir else f"{safe_id}AutoTests.cs"
        else:
            rel_test = f"{safe_id}AutoTests.cs"
    else:
        rel_test = output_rel or f"tests/test_gen_{safe_id}.py"
    target_path = (root / rel_test).resolve()
    if not target_path.is_relative_to(root):
        raise ValueError(f"Output test path escapes workspace: {rel_test}")

    used_mode = mode.strip().lower()
    tokens_used = {"carbon_input_tokens": 0, "carbon_output_tokens": 0, "carbon_total_tokens": 0}
    warning = ""

    if lang == "go":
        pkg_name = signatures[0]["module"] if signatures else "main"
        if used_mode == "carbon":
            warning = "Carbon generation for Go is not supported yet; fell back to 0-token AST scaffold."
            used_mode = "ast_fallback"
        else:
            used_mode = "ast"
        code = build_ast_test_code_go(signatures, package_name=pkg_name)
    elif lang in ("dotnet", "cs", "csharp"):
        ns = signatures[0]["module"] if signatures else "Demo"
        eff_fw = (framework or _detect_dotnet_test_framework(root)).strip().lower()
        if used_mode == "carbon":
            warning = "Carbon generation for .NET is not supported yet; fell back to 0-token AST scaffold."
            used_mode = "ast_fallback"
        else:
            used_mode = "ast"
        code = build_ast_test_code_dotnet(signatures, namespace=ns, framework=eff_fw)
    elif lang in ("js", "ts"):
        eff_fw = (framework or "jest").strip().lower()
        if used_mode == "carbon":
            try:
                live_backend = backend or GeminiRESTBackend()
                policy = load_policy(spec.workspace_root)
                source_files = sorted({s["file"] for s in signatures})
                code, status = _synthesize_js_with_carbon(
                    signatures,
                    eff_fw,
                    source_files,
                    live_backend,
                    policy,
                    suffix=".js" if lang == "js" else ".ts",
                )
            except Exception as exc:
                code, status = "", f"llm_error:{exc}"
            if status != "ok":
                warning = f"Carbon JS generation returned {status}; fell back to 0-token AST scaffold."
                code = build_ast_test_code_js(signatures, eff_fw, test_file_rel=rel_test)
                used_mode = "ast_fallback"
        else:
            used_mode = "ast"
            code = build_ast_test_code_js(signatures, eff_fw, test_file_rel=rel_test)
    elif used_mode == "carbon":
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

    if used_mode == "carbon" and lang == "python" and not has_behavior_assertion(code, signatures):
        raise ValueError("Generated Python tests require a direct target assertion against an independent expectation")
    quality = "ORACLE_REVIEW_REQUIRED" if used_mode == "carbon" else "SMOKE_ONLY"
    marker = "# " if rel_test.endswith(".py") else "// "
    code = marker + quality + "\n" + code
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(code, encoding="utf-8")

    spec_hash = spec.spec_hash
    if lock_spec:
        updated = _lock_test_in_spec(root, spec.task_id, rel_test)
        spec_hash = updated.spec_hash

    return {
        "ok": True,
        "task_id": spec.task_id,
        "spec_id": spec.task_id,
        "language": lang,
        "mode": used_mode,
        "test_quality": quality,
        "functional_evidence": False,
        "test_file": rel_test,
        "test_code": code,
        "functions_covered": [f"{s['module']}.{s['function']}" for s in signatures],
        "spec_locked": bool(lock_spec),
        "spec_hash": spec_hash,
        "tokens_used": tokens_used,
        "warning": warning,
        "code_preview": code[:1200],
    }
