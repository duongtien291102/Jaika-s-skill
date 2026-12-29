"""Zero-token property-based & edge-case fuzzer for Python functions in Rattel."""

from __future__ import annotations

import ast
import json
import subprocess
from . import governor
import sys
import time
from pathlib import Path
from typing import Any

from .project_runner import _build_safe_env, inventory_project

# Modules whose presence in a file disqualifies it from automatic fuzzing (side-effect safety).
_UNSAFE_MODULES = frozenset({
    "subprocess",
    "socket",
    "requests",
    "urllib",
    "http",
    "httpx",
    "aiohttp",
    "shutil",
    "ftplib",
    "smtplib",
    "sqlite3",
    "psycopg",
    "psycopg2",
    "pymongo",
    "ctypes",
    "multiprocessing",
    "tkinter",
    "webbrowser",
    "signal",
})

# Builtin/attribute calls inside a function body that disqualify it from auto-fuzzing.
_UNSAFE_CALL_NAMES = frozenset({"open", "eval", "exec", "compile", "input", "__import__", "exit", "quit"})
_UNSAFE_ATTR_CALLS = frozenset({
    "system",
    "popen",
    "remove",
    "unlink",
    "rmdir",
    "rmtree",
    "write_text",
    "write_bytes",
    "mkdir",
    "makedirs",
    "rename",
    "replace",
    "chmod",
    "chown",
})

_SKIP_FILENAMES = frozenset({"__init__.py", "__main__.py", "setup.py", "conftest.py"})
_SKIP_DIR_NAMES = frozenset({"tests", "test", "scripts", "migrations", "examples"})


def _is_test_or_skip_path(rel_path: str) -> bool:
    p = Path(rel_path)
    if p.name in _SKIP_FILENAMES:
        return True
    if p.name.startswith("test_") or p.name.endswith("_test.py"):
        return True
    if any(part.lower() in _SKIP_DIR_NAMES for part in p.parts[:-1]):
        return True
    return False


def _has_contract_decorator(fn: ast.FunctionDef) -> bool:
    for dec in fn.decorator_list:
        target = dec.func if isinstance(dec, ast.Call) else dec
        if isinstance(target, ast.Name) and target.id == "contract":
            return True
        if isinstance(target, ast.Attribute) and target.attr == "contract":
            return True
    return False


def _parse_type_annotation(node: ast.AST | None) -> str | None:
    """Normalize a supported AST type annotation into a compact type tag, or None if unsupported."""
    if node is None:
        return None
    if isinstance(node, ast.Name):
        if node.id in {"int", "float", "str", "bool", "list", "dict", "set", "tuple", "bytes"}:
            return node.id
        return None
    if isinstance(node, ast.Constant) and node.value is None:
        return "None"
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        left = _parse_type_annotation(node.left)
        right = _parse_type_annotation(node.right)
        if left == "None" and right and right != "None":
            return f"optional:{right}"
        if right == "None" and left and left != "None":
            return f"optional:{left}"
        return left or right
    if isinstance(node, ast.Subscript):
        base = node.value.id if isinstance(node.value, ast.Name) else (
            node.value.attr if isinstance(node.value, ast.Attribute) else ""
        )
        base_lower = base.lower()
        if base_lower == "optional":
            inner = _parse_type_annotation(node.slice)
            return f"optional:{inner}" if inner else None
        if base_lower == "union" and isinstance(node.slice, ast.Tuple):
            parts = [_parse_type_annotation(elt) for elt in node.slice.elts]
            has_none = "None" in parts
            non_none = [p for p in parts if p and p != "None"]
            if non_none:
                return f"optional:{non_none[0]}" if has_none else non_none[0]
            return None
        if base_lower in {"list", "sequence", "iterable"}:
            inner = _parse_type_annotation(node.slice)
            return f"list:{inner}" if inner else "list:int"
        if base_lower in {"set", "frozenset"}:
            inner = _parse_type_annotation(node.slice)
            return f"set:{inner}" if inner else "set:int"
        if base_lower in {"dict", "mapping"} and isinstance(node.slice, ast.Tuple) and len(node.slice.elts) == 2:
            k_type = _parse_type_annotation(node.slice.elts[0]) or "str"
            v_type = _parse_type_annotation(node.slice.elts[1]) or "int"
            return f"dict:{k_type}:{v_type}"
        if base_lower == "tuple":
            return "tuple:int"
    return None


def _file_has_unsafe_imports(tree: ast.Module) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in _UNSAFE_MODULES:
                    return True
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module.split(".")[0] in _UNSAFE_MODULES:
                return True
    return False


def _fn_body_has_unsafe_calls(fn: ast.FunctionDef) -> bool:
    for node in ast.walk(fn):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in _UNSAFE_CALL_NAMES:
                return True
            if isinstance(node.func, ast.Attribute) and node.func.attr in _UNSAFE_ATTR_CALLS:
                return True
    return False


def discover_fuzz_targets(root: str | Path, files: list[str] | None = None) -> list[dict[str, Any]]:
    """Statically discover pure, typed (or @contract) Python functions safe to auto-fuzz."""
    root_path = Path(root).resolve()
    if files is None:
        files, _, _ = inventory_project(root_path)

    targets: list[dict[str, Any]] = []
    for rel in files:
        if not rel.endswith(".py") or _is_test_or_skip_path(rel):
            continue
        file_path = root_path / rel
        try:
            source = file_path.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(source, filename=rel)
        except (OSError, SyntaxError):
            continue
        if _file_has_unsafe_imports(tree):
            continue

        for node in tree.body:
            if not isinstance(node, ast.FunctionDef):
                continue
            has_contract = _has_contract_decorator(node)
            if node.name.startswith("_") and not has_contract:
                continue
            if _fn_body_has_unsafe_calls(node):
                continue

            all_args = list(node.args.posonlyargs) + list(node.args.args) + list(node.args.kwonlyargs)
            if not all_args:
                continue
            if node.args.vararg or node.args.kwarg:
                continue

            params: list[dict[str, str]] = []
            supported = True
            for arg in all_args:
                if arg.arg in {"self", "cls"}:
                    supported = False
                    break
                tag = _parse_type_annotation(arg.annotation)
                if tag is None:
                    supported = False
                    break
                params.append({"name": arg.arg, "type": tag})

            if not supported or not params:
                continue

            targets.append({
                "file": rel,
                "function": node.name,
                "lineno": node.lineno,
                "has_contract": has_contract,
                "params": params,
            })

    return targets


_WORKER_SCRIPT = r'''
import importlib.util
import json
import math
import random
import sys
from pathlib import Path

payload = json.loads(sys.stdin.read())
root = Path(payload["root"]).resolve()
targets = payload["targets"]
max_cases = int(payload.get("max_cases", 25))
seed = int(payload.get("seed", 42))

sys.path.insert(0, str(root))

# Sandboxed audit hook: block network, subprocess, and destructive filesystem ops while fuzzing.
_BLOCKED_PREFIXES = ("socket.", "subprocess.", "os.system", "os.popen", "os.remove", "os.unlink", "os.rmdir")
def _fuzz_audit(event, args):
    if event.startswith(_BLOCKED_PREFIXES):
        raise PermissionError(f"Fuzzer audit hook blocked {event}")
    if event == "open" and len(args) >= 2:
        mode = str(args[1] or "r")
        if any(ch in mode for ch in ("w", "a", "x", "+")):
            raise PermissionError(f"Fuzzer audit hook blocked write open({mode!r})")

sys.addaudithook(_fuzz_audit)

rng = random.Random(seed)

def _edge_values(tag: str):
    if tag.startswith("optional:"):
        inner = tag.split(":", 1)[1]
        return [None] + _edge_values(inner)
    if tag == "int":
        return [0, 1, -1, 2, -2, 10, -10, 100, -100, 10**6, -10**6]
    if tag == "float":
        return [0.0, -0.0, 1.0, -1.0, 0.5, 100.0, -100.0, 1e6, -1e6, float("nan"), float("inf"), float("-inf")]
    if tag == "bool":
        return [True, False]
    if tag == "str":
        return ["", " ", "a", "0", "-1", "Tieng Viet", "' OR 1=1 --", "<script>alert(1)</script>", "\n\t", "x" * 128]
    if tag == "bytes":
        return [b"", b"a", b"\x00\xff"]
    if tag.startswith("list:"):
        inner = tag.split(":", 1)[1]
        ev = _edge_values(inner)
        return [[], [ev[0]], ev[:3], [ev[-1], ev[0]]]
    if tag.startswith("set:"):
        inner = tag.split(":", 1)[1]
        ev = _edge_values(inner)
        return [set(), {ev[0]}, set(ev[:3])]
    if tag.startswith("tuple:"):
        return [(), (0,), (1, -1)]
    if tag.startswith("dict:"):
        parts = tag.split(":")
        k_ev = _edge_values(parts[1]) if len(parts) > 1 else ["a"]
        v_ev = _edge_values(parts[2]) if len(parts) > 2 else [0]
        return [{}, {k_ev[0]: v_ev[0]}]
    return [0]

def _random_value(tag: str):
    if tag.startswith("optional:"):
        if rng.random() < 0.2:
            return None
        return _random_value(tag.split(":", 1)[1])
    if tag == "int":
        return rng.randint(-1000, 1000)
    if tag == "float":
        return round(rng.uniform(-1000.0, 1000.0), 4)
    if tag == "bool":
        return rng.choice([True, False])
    if tag == "str":
        alphabet = "abcXYZ0123_- /"
        n = rng.randint(0, 16)
        return "".join(rng.choice(alphabet) for _ in range(n))
    if tag == "bytes":
        return bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 8)))
    if tag.startswith("list:"):
        inner = tag.split(":", 1)[1]
        return [_random_value(inner) for _ in range(rng.randint(0, 5))]
    if tag.startswith("set:"):
        inner = tag.split(":", 1)[1]
        return {_random_value(inner) for _ in range(rng.randint(0, 4))}
    if tag.startswith("tuple:"):
        return tuple(rng.randint(-50, 50) for _ in range(rng.randint(0, 4)))
    if tag.startswith("dict:"):
        parts = tag.split(":")
        kt = parts[1] if len(parts) > 1 else "str"
        vt = parts[2] if len(parts) > 2 else "int"
        return {_random_value(kt): _random_value(vt) for _ in range(rng.randint(0, 3))}
    return 0

def _safe_repr(val):
    try:
        s = repr(val)
        return s if len(s) <= 160 else s[:157] + "..."
    except Exception:
        return "<unrepr>"

strict_child = payload.get("strict_child", False)
loaded_mods = {}
total_cases = 0
passed_cases = 0
precondition_filtered = 0
handled_rejections = 0
failures = []
targets_tested = 0

CRASH_TYPES = (
    ZeroDivisionError,
    IndexError,
    KeyError,
    OverflowError,
    RecursionError,
    AttributeError,
    AssertionError,
    RuntimeError,
    PermissionError,
)

for idx, t in enumerate(targets):
    rel = t["file"]
    fn_name = t["function"]
    params = t["params"]
    file_path = root / rel

    if rel not in loaded_mods:
        try:
            mod_name = f"_rattel_fuzz_mod_{idx}"
            spec = importlib.util.spec_from_file_location(mod_name, str(file_path))
            if spec is None or spec.loader is None:
                loaded_mods[rel] = None
            else:
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                loaded_mods[rel] = mod
        except Exception as exc:
            if strict_child and isinstance(exc, MemoryError):
                sys.exit(86)
            loaded_mods[rel] = None

    mod = loaded_mods.get(rel)
    if mod is None or not hasattr(mod, fn_name):
        continue
    fn = getattr(mod, fn_name)
    if not callable(fn):
        continue

    targets_tested += 1
    # Build deterministic edge cases first, then seeded random cases.
    edge_pools = [_edge_values(p["type"]) for p in params]
    max_edge_len = max(len(pool) for pool in edge_pools)
    cases = []
    for i in range(min(max_edge_len, max_cases)):
        cases.append({p["name"]: edge_pools[j][i % len(edge_pools[j])] for j, p in enumerate(params)})
    while len(cases) < max_cases:
        cases.append({p["name"]: _random_value(p["type"]) for p in params})

    fn_failed = False
    for kwargs in cases:
        total_cases += 1
        try:
            fn(**kwargs)
            passed_cases += 1
        except Exception as exc:
            if strict_child and isinstance(exc, MemoryError):
                sys.exit(86)
            cls_name = type(exc).__name__
            msg = str(exc)
            if cls_name == "ContractViolationError":
                if "Precondition" in msg or "requires" in msg.lower():
                    precondition_filtered += 1
                else:
                    failures.append({
                        "file": rel,
                        "function": fn_name,
                        "lineno": t["lineno"],
                        "kind": "contract_violation",
                        "exception": cls_name,
                        "message": msg[:300],
                        "inputs": {k: _safe_repr(v) for k, v in kwargs.items()},
                    })
                    fn_failed = True
                    break
            elif isinstance(exc, CRASH_TYPES):
                failures.append({
                    "file": rel,
                    "function": fn_name,
                    "lineno": t["lineno"],
                    "kind": "crash",
                    "exception": cls_name,
                    "message": msg[:300],
                    "inputs": {k: _safe_repr(v) for k, v in kwargs.items()},
                })
                fn_failed = True
                break
            else:
                # ValueError / TypeError on adversarial inputs are treated as valid domain rejections.
                handled_rejections += 1
        if fn_failed:
            break

print(json.dumps({
    "targets_tested": targets_tested,
    "total_cases_run": total_cases,
    "passed_cases": passed_cases,
    "precondition_filtered": precondition_filtered,
    "handled_rejections": handled_rejections,
    "failures": failures,
}, ensure_ascii=False))
'''


def fuzz_project(
    folder: str | Path,
    *,
    max_cases: int = 25,
    seed: int = 42,
    timeout_s: int = 15,
    files: list[str] | None = None,
) -> dict[str, Any]:
    """Run zero-token property/edge-case fuzzing on pure typed Python functions in a local subprocess for trusted projects."""
    start = time.perf_counter()
    root = Path(folder).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Directory not found: {root}")

    from .trust import require_trust
    require_trust(root)
    targets = discover_fuzz_targets(root, files=files)
    if not targets:
        return {
            "passed": False,
            "status": "INCOMPLETE",
            "seed": seed,
            "max_cases_per_function": max_cases,
            "targets_discovered": 0,
            "targets_tested": 0,
            "total_cases_run": 0,
            "passed_cases": 0,
            "precondition_filtered": 0,
            "handled_rejections": 0,
            "failures": [],
            "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
        }

    budget = governor.active.get()
    strict_child = bool(budget and budget.strict_children)
    stdin_payload = json.dumps({
        "root": str(root),
        "targets": targets,
        "max_cases": max(1, min(int(max_cases), 200)),
        "strict_child": strict_child,
        "seed": int(seed),
    })

    try:
        proc = governor.run(
            [sys.executable, "-c", _WORKER_SCRIPT],
            input=stdin_payload,
            cwd=str(root),
            env=_build_safe_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            check=False,
            memory_error_exit=governor.MEMORY_ERROR_EXIT if strict_child else None,
        )
    except subprocess.TimeoutExpired:
        return {
            "passed": False,
            "seed": seed,
            "max_cases_per_function": max_cases,
            "targets_discovered": len(targets),
            "targets_tested": 0,
            "total_cases_run": 0,
            "passed_cases": 0,
            "precondition_filtered": 0,
            "handled_rejections": 0,
            "failures": [{
                "file": "",
                "function": "<fuzzer>",
                "lineno": 0,
                "kind": "timeout",
                "exception": "TimeoutExpired",
                "message": f"Fuzzer timed out after {timeout_s}s (possible infinite loop).",
                "inputs": {},
            }],
            "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
        }

    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    stdout_lines = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]
    parsed: dict[str, Any] = {}
    if stdout_lines:
        try:
            parsed = json.loads(stdout_lines[-1])
        except json.JSONDecodeError:
            parsed = {}

    if proc.returncode != 0 or not parsed:
        err_msg = (proc.stderr or proc.stdout or f"worker exited with {proc.returncode}").strip()[:300]
        return {
            "passed": False,
            "seed": seed,
            "max_cases_per_function": max_cases,
            "targets_discovered": len(targets),
            "targets_tested": 0,
            "total_cases_run": 0,
            "passed_cases": 0,
            "precondition_filtered": 0,
            "handled_rejections": 0,
            "failures": [{
                "file": "",
                "function": "<fuzzer>",
                "lineno": 0,
                "kind": "worker_error",
                "exception": "SubprocessError",
                "message": err_msg,
                "inputs": {},
            }],
            "elapsed_ms": elapsed_ms,
        }

    failures = parsed.get("failures") or []
    return {
        "passed": not failures and parsed.get("passed_cases", 0) > 0 and parsed.get("targets_tested") == len(targets),
        "seed": seed,
        "max_cases_per_function": max_cases,
        "targets_discovered": len(targets),
        "targets_tested": int(parsed.get("targets_tested", 0)),
        "total_cases_run": int(parsed.get("total_cases_run", 0)),
        "passed_cases": int(parsed.get("passed_cases", 0)),
        "precondition_filtered": int(parsed.get("precondition_filtered", 0)),
        "handled_rejections": int(parsed.get("handled_rejections", 0)),
        "failures": failures,
        "elapsed_ms": elapsed_ms,
    }


def fuzz_to_inspect_items(fuzz_report: dict[str, Any]) -> list[dict[str, Any]]:
    """Convert a fuzz_project() report into Rattel inspect_project item dicts."""
    items: list[dict[str, Any]] = []
    failures = fuzz_report.get("failures") or []
    if failures:
        for f in failures:
            inputs_str = ", ".join(f"{k}={v}" for k, v in (f.get("inputs") or {}).items())
            items.append({
                "kind": "fail",
                "scope": "fuzz",
                "file": f.get("file") or "",
                "title": f"Fuzz {f.get('file')}:{f.get('function')}() [{f.get('exception')}]",
                "detail": f"Repro input: ({inputs_str})\n{f.get('message')}",
            })
    elif fuzz_report.get("passed"):
        items.append({
            "kind": "pass",
            "scope": "fuzz",
            "file": "",
            "title": (
                f"Auto-Fuzz (0-token): {fuzz_report['targets_tested']} fn(s), "
                f"{fuzz_report['total_cases_run']} cases (seed={fuzz_report['seed']})"
            ),
            "detail": (
                f"passed={fuzz_report['passed_cases']}, "
                f"precondition_filtered={fuzz_report['precondition_filtered']}, "
                f"handled_rejections={fuzz_report['handled_rejections']} "
                f"in {fuzz_report['elapsed_ms']} ms"
            ),
        })
    else:
        items.append({
            "kind": "skip",
            "scope": "fuzz",
            "file": "",
            "title": "Auto-Fuzz (0-token)",
            "detail": "No pure typed Python functions discovered for automatic fuzzing.",
        })
    return items
