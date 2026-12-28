"""Optional Property-Based Testing (PBT) runner using Hypothesis (0 LLM tokens).

Executes generated property checks in a local subprocess for trusted projects with a minimal
allowlisted environment (never inherits API keys or secrets). Fails gracefully
with `available: False` if `hypothesis` is not installed.
"""

from __future__ import annotations

import ast
import json
import subprocess
from . import governor
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from .project_runner import _build_safe_env

try:
    import hypothesis  # type: ignore[import-untyped]  # noqa: F401

    _HYPOTHESIS_AVAILABLE = True
except ImportError:
    _HYPOTHESIS_AVAILABLE = False


def is_hypothesis_available() -> bool:
    return _HYPOTHESIS_AVAILABLE


def _strategy_for_annotation(ann: ast.AST | None) -> str | None:
    if ann is None:
        return None
    raw = ast.unparse(ann).strip()
    if raw == "int":
        return "st.integers(min_value=-1000, max_value=1000)"
    if raw == "float":
        return "st.floats(allow_nan=False, allow_infinity=False, min_value=-1e6, max_value=1e6)"
    if raw == "bool":
        return "st.booleans()"
    if raw == "str":
        return "st.text(max_size=40)"
    if raw in ("list[int]", "List[int]"):
        return "st.lists(st.integers(min_value=-100, max_value=100), max_size=20)"
    if raw in ("list[str]", "List[str]"):
        return "st.lists(st.text(max_size=20), max_size=10)"
    if raw.startswith("Optional[") and raw.endswith("]"):
        inner = raw[9:-1].strip()
        inner_st = _strategy_for_annotation(ast.parse(inner, mode="eval").body)
        if inner_st:
            return f"st.none() | {inner_st}"
    return None


def _build_pbt_script(
    target_file: Path,
    functions: list[dict[str, Any]],
    *,
    max_examples: int,
    seed: int,
) -> str:
    header = [
        "import importlib.util, json, sys",
        "from hypothesis import given, settings, strategies as st, HealthCheck, seed as h_seed",
        f"spec = importlib.util.spec_from_file_location('_pbt_target', {str(target_file)!r})",
        "mod = importlib.util.module_from_spec(spec)",
        "spec.loader.exec_module(mod)",
        "findings = []",
    ]
    body: list[str] = []
    for idx, fn in enumerate(functions):
        name = fn["name"]
        param_names = [p["name"] for p in fn["params"]]
        strategies = ", ".join(p["strategy"] for p in fn["params"])
        args_pass = ", ".join(param_names)
        body.extend([
            f"@h_seed({seed + idx})",
            f"@settings(max_examples={max_examples}, deadline=None, suppress_health_check=[HealthCheck.too_slow])",
            f"@given({strategies})",
            f"def _check_{idx}({args_pass}):",
            f"    res = getattr(mod, {name!r})({args_pass})",
            f"    if not ({fn.get('property_expr') or 'True'}):",
            "        raise AssertionError('property violated')",
            "try:",
            f"    _check_{idx}()",
            f"    findings.append({{'function': {name!r}, 'status': 'PASS', 'detail': 'Hypothesis passed {max_examples} examples'}})",
            "except Exception as exc:",
            "    msg = f'{exc.__class__.__name__}: {exc}' if str(exc) else exc.__class__.__name__",
            f"    findings.append({{'function': {name!r}, 'status': 'COUNTEREXAMPLE', 'detail': msg[:500]}})",
        ])
    footer = ["print(json.dumps(findings))"]
    return "\n".join(header + body + footer) + "\n"


def run_pbt_file(
    file_path: str | Path,
    *,
    max_examples: int = 50,
    seed: int = 42,
    timeout_s: int = 15,
    properties: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Run Hypothesis property-based testing on pure typed top-level functions in a Python file."""
    start = time.perf_counter()
    from .trust import require_trust
    require_trust(Path(file_path).resolve().parent)
    if not _HYPOTHESIS_AVAILABLE:
        return {
            "available": False,
            "file": str(file_path),
            "functions_tested": 0,
            "passed": False,
            "status": "INCOMPLETE",
            "counterexamples": [],
            "results": [],
            "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
        }

    path = Path(file_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {path}")

    tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"), filename=str(path))
    props = properties or {}
    targets: list[dict[str, Any]] = []
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef) or node.name.startswith("_"):
            continue
        if node.args.vararg or node.args.kwarg or not node.args.args:
            continue
        params: list[dict[str, str]] = []
        ok = True
        for arg in node.args.args:
            st_expr = _strategy_for_annotation(arg.annotation)
            if st_expr is None:
                ok = False
                break
            params.append({"name": arg.arg, "strategy": st_expr})
        if not ok:
            continue
        targets.append({
            "name": node.name,
            "params": params,
            "property_expr": props.get(node.name, "res is not None"),
        })

    if not targets:
        return {
            "available": True,
            "file": str(path),
            "functions_tested": 0,
            "passed": False,
            "status": "INCOMPLETE",
            "counterexamples": [],
            "results": [],
            "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
        }

    script = _build_pbt_script(path, targets, max_examples=max_examples, seed=seed)
    tmp_script: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", suffix="_pbt.py", encoding="utf-8", delete=False) as tf:
            tf.write(script)
            tmp_script = Path(tf.name)
        proc = governor.run(
            [sys.executable, str(tmp_script)],
            env=_build_safe_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
        )
        if proc.returncode != 0:
            return {
                "available": True,
                "file": str(path),
                "functions_tested": len(targets),
                "passed": False,
                "counterexamples": [{"function": "<pbt>", "status": "ERROR", "detail": (proc.stderr or proc.stdout)[-500:]}],
                "results": [],
                "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
            }
        results = json.loads(proc.stdout.strip().splitlines()[-1])
        ces = [r for r in results if r.get("status") == "COUNTEREXAMPLE"]
        return {
            "available": True,
            "file": str(path),
            "functions_tested": len(results),
            "passed": len(results) == len(targets) and all(r.get("status") == "PASS" for r in results),
            "counterexamples": ces,
            "results": results,
            "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
        }
    except subprocess.TimeoutExpired:
        return {
            "available": True,
            "file": str(path),
            "functions_tested": len(targets),
            "passed": False,
            "counterexamples": [{"function": "<pbt>", "status": "TIMEOUT", "detail": f"Timed out after {timeout_s}s"}],
            "results": [],
            "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
        }
    finally:
        if tmp_script is not None and tmp_script.exists():
            try:
                tmp_script.unlink()
            except OSError:
                pass
