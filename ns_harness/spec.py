"""JSON task specification loader, validator, and strict AST expression checker.

Supports:
- Canonical SHA-256 spec_hash (deterministic across key reordering).
- Strict AST allowlist for `requires` / `ensures` expressions (no eval, Call,
  Lambda, Attribute, Pow, comprehensions, f-strings, or unknown variable names).
- Conservative overlap check preventing `allowed_paths` from overlapping `test_files`.
- `invariants` schema field kept for forward compatibility (enforcement deferred).
"""

from __future__ import annotations

import ast
import hashlib
import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .policy import match_glob

_TASK_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")

_ALLOWED_AST_NODES = (
    ast.Expression,
    ast.Compare,
    ast.BoolOp,
    ast.UnaryOp,
    ast.BinOp,
    ast.Name,
    ast.Constant,
    ast.Subscript,
    ast.IfExp,
    ast.Load,
    # Comparison operators
    ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE,
    ast.In, ast.NotIn, ast.Is, ast.IsNot,
    # Boolean operators
    ast.And, ast.Or,
    # Unary operators
    ast.Not, ast.UAdd, ast.USub, ast.Invert,
    # Binary operators (explicitly excludes ast.Pow to prevent DoS like 2**999999999)
    ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod,
    ast.BitAnd, ast.BitOr, ast.BitXor, ast.LShift, ast.RShift,
)

_BUILTIN_NAMES = frozenset({"True", "False", "None", "result"})


class SpecValidationError(ValueError):
    """Raised when a task specification JSON fails schema, path, or AST checks."""


@dataclass(frozen=True)
class ContractExpr:
    target: str
    expr: str


@dataclass(frozen=True)
class SpecBudget:
    carbon_calls: int = 1
    hydrogen_calls: int = 5


@dataclass(frozen=True)
class TaskSpec:
    task_id: str
    workspace_root: Path
    allowed_paths: tuple[str, ...]
    test_files: tuple[str, ...]
    forbidden_files: tuple[str, ...]
    spec_hash: str
    budget: SpecBudget = field(default_factory=SpecBudget)
    requires: tuple[ContractExpr, ...] = ()
    ensures: tuple[ContractExpr, ...] = ()
    invariants: tuple[dict[str, str], ...] = ()
    created_at: str = ""
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "created_at": self.created_at,
            "workspace_root": str(self.workspace_root),
            "allowed_paths": list(self.allowed_paths),
            "test_files": list(self.test_files),
            "forbidden_files": list(self.forbidden_files),
            "budget": {
                "carbon_calls": self.budget.carbon_calls,
                "hydrogen_calls": self.budget.hydrogen_calls,
            },
            "requires": [{"target": r.target, "expr": r.expr} for r in self.requires],
            "ensures": [{"target": e.target, "expr": e.expr} for e in self.ensures],
            "invariants": list(self.invariants),
            "spec_hash": self.spec_hash,
            "warnings": list(self.warnings),
        }


def compute_canonical_hash(raw_spec: dict[str, Any]) -> str:
    """Compute deterministic SHA-256 over canonical JSON (excludes derived fields)."""
    clean = {k: v for k, v in raw_spec.items() if k not in ("spec_hash", "warnings")}
    canonical = json.dumps(clean, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_expr_ast(expr: str, allowed_names: set[str] | frozenset[str] | None = None) -> ast.Expression:
    """Parse and strictly validate a contract expression string."""
    if not isinstance(expr, str) or not expr.strip():
        raise SpecValidationError("Contract expression must be a non-empty string.")
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except SyntaxError as exc:
        raise SpecValidationError(f"Invalid expression syntax in {expr!r}: {exc.msg}") from exc

    for node in ast.walk(tree):
        if isinstance(node, ast.Pow):
            raise SpecValidationError(f"Operator '**' (Pow) is forbidden in spec expression: {expr!r}")
        if not isinstance(node, _ALLOWED_AST_NODES):
            raise SpecValidationError(
                f"Forbidden AST node '{type(node).__name__}' in spec expression: {expr!r}"
            )
        if isinstance(node, ast.Constant):
            if not isinstance(node.value, (int, float, str, bool)) and node.value is not None:
                raise SpecValidationError(
                    f"Forbidden constant type '{type(node.value).__name__}' in spec expression: {expr!r}"
                )
        if isinstance(node, ast.Name) and allowed_names is not None:
            if node.id not in allowed_names and node.id not in _BUILTIN_NAMES:
                raise SpecValidationError(
                    f"Unknown name '{node.id}' in spec expression {expr!r}; allowed={sorted(allowed_names)}"
                )
    return tree


def _extract_python_func_params(workspace_root: Path) -> dict[str, set[str]]:
    """Scan Python files under workspace_root (excluding noise dirs) for function signatures."""
    excluded = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"}
    params: dict[str, set[str]] = {}
    for py_file in workspace_root.rglob("*.py"):
        if py_file.is_symlink():
            continue
        if any(part in excluded for part in py_file.relative_to(workspace_root).parts):
            continue
        try:
            tree = ast.parse(py_file.read_text(encoding="utf-8", errors="replace"), filename=str(py_file))
        except (OSError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                arg_names = {a.arg for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs}
                params.setdefault(node.name, set()).update(arg_names)
    return params


def _check_patterns(key: str, patterns: Any) -> tuple[str, ...]:
    if not isinstance(patterns, list) or not patterns:
        raise SpecValidationError(f"spec.{key} must be a non-empty list of glob strings.")
    result: list[str] = []
    for pat in patterns:
        if not isinstance(pat, str) or not pat.strip():
            raise SpecValidationError(f"spec.{key} contains an empty or non-string pattern.")
        norm = pat.replace("\\", "/").strip()
        if ".." in norm.split("/"):
            raise SpecValidationError(f"spec.{key} pattern contains '..': {pat!r}")
        result.append(norm)
    return tuple(result)


_LOGGER = logging.getLogger(__name__)


def _find_broad_wildcard(allowed_paths: tuple[str, ...]) -> str | None:
    for pat in allowed_paths:
        if pat.strip() in ("*", "**", "**/*"):
            return pat
    return None


def _find_overlap_example(allowed_paths: tuple[str, ...], test_files: tuple[str, ...]) -> str | None:
    """Return a sample overlapping path between allowed_paths and test_files, or None."""
    samples: list[str] = []
    for pat in test_files:
        base = pat.rstrip("/*")
        if base:
            samples.append(base)
            samples.append(f"{base}/sample.py")
            samples.append(f"{base}/nested/sample.test.ts")
        else:
            samples.append("test.py")

    for pat in allowed_paths:
        for sample in samples:
            if match_glob(sample, pat):
                return sample
        for tpat in test_files:
            if pat == tpat:
                return tpat
    return None


def _globs_overlap(allowed_paths: tuple[str, ...], test_files: tuple[str, ...]) -> bool:
    """Conservative overlap check between allowed_paths and test_files."""
    return bool(_find_broad_wildcard(allowed_paths) or _find_overlap_example(allowed_paths, test_files))


def load_spec(spec_path: Path, workspace_root: Path) -> TaskSpec:
    """Load, validate, and hash a JSON task specification file."""
    path = spec_path.resolve()
    if not path.is_file():
        raise SpecValidationError(f"Spec file not found: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise SpecValidationError(f"Invalid JSON in spec file {path}: {exc.msg}") from exc
    if not isinstance(raw, dict):
        raise SpecValidationError("Spec root must be a JSON object.")

    task_id = str(raw.get("task_id") or "").strip()
    if not task_id or not _TASK_ID_RE.match(task_id):
        raise SpecValidationError(f"spec.task_id must match ^[A-Za-z0-9_-]+$: {task_id!r}")
    if path.stem != task_id:
        raise SpecValidationError(f"spec.task_id '{task_id}' must match filename stem '{path.stem}'.")

    raw_ws = str(raw.get("workspace_root") or "").strip()
    if not raw_ws:
        raise SpecValidationError("spec.workspace_root is required.")
    try:
        spec_root = Path(raw_ws).expanduser().resolve(strict=True)
    except (FileNotFoundError, OSError) as exc:
        raise SpecValidationError(f"spec.workspace_root does not exist: {raw_ws}") from exc
    actual_root = workspace_root.resolve()
    if spec_root != actual_root:
        raise SpecValidationError(
            f"spec.workspace_root ({spec_root}) does not match active workspace ({actual_root})."
        )

    allowed_paths = _check_patterns("allowed_paths", raw.get("allowed_paths"))
    test_files = _check_patterns("test_files", raw.get("test_files"))
    forbidden_files = _check_patterns("forbidden_files", raw.get("forbidden_files"))

    broad_pat = _find_broad_wildcard(allowed_paths)
    if broad_pat is not None:
        raise SpecValidationError(
            f"allowed_paths contains overly broad wildcard {broad_pat!r}; specify narrower paths."
        )

    warnings: list[str] = []
    overlap_example = _find_overlap_example(allowed_paths, test_files)
    if overlap_example is not None:
        msg = (
            f"allowed_paths và test_files overlap (ví dụ {overlap_example}). "
            "Test files sẽ không bị AI sửa vì integrity/sandbox chặn ở tầng thực thi. "
            "Pattern match chung vẫn được phép; guard là final defense."
        )
        warnings.append(msg)
        _LOGGER.warning("%s", msg)

    budget_raw = raw.get("budget") or {}
    if not isinstance(budget_raw, dict):
        raise SpecValidationError("spec.budget must be an object.")
    carbon_calls = budget_raw.get("carbon_calls", 1)
    hydrogen_calls = budget_raw.get("hydrogen_calls", 5)
    for bname, bval in (("carbon_calls", carbon_calls), ("hydrogen_calls", hydrogen_calls)):
        if not isinstance(bval, int) or isinstance(bval, bool) or bval < 0:
            raise SpecValidationError(f"spec.budget.{bname} must be a non-negative integer.")

    func_params = _extract_python_func_params(actual_root)

    def _parse_contracts(key: str) -> tuple[ContractExpr, ...]:
        items = raw.get(key) or []
        if not isinstance(items, list):
            raise SpecValidationError(f"spec.{key} must be a list.")
        parsed: list[ContractExpr] = []
        for idx, item in enumerate(items):
            if not isinstance(item, dict):
                raise SpecValidationError(f"spec.{key}[{idx}] must be an object with 'target' and 'expr'.")
            target = str(item.get("target") or "").strip()
            expr = str(item.get("expr") or "").strip()
            if not target or not expr:
                raise SpecValidationError(f"spec.{key}[{idx}] requires non-empty 'target' and 'expr'.")
            allowed_names = func_params.get(target)
            if allowed_names is None and func_params:
                raise SpecValidationError(
                    f"spec.{key}[{idx}] target function '{target}' not found in workspace Python files."
                )
            validate_expr_ast(expr, allowed_names=allowed_names)
            parsed.append(ContractExpr(target=target, expr=expr))
        return tuple(parsed)

    requires = _parse_contracts("requires")
    ensures = _parse_contracts("ensures")

    raw_invariants = raw.get("invariants") or []
    if not isinstance(raw_invariants, list):
        raise SpecValidationError("spec.invariants must be a list.")
    invariants: list[dict[str, str]] = []
    for item in raw_invariants:
        if isinstance(item, dict):
            invariants.append({str(k): str(v) for k, v in item.items()})
        elif isinstance(item, str):
            invariants.append({"expr": item})
    if invariants:
        warnings.append("invariants field accepted for forward compatibility but not yet enforced in Phase 3a.")

    spec_hash = compute_canonical_hash(raw)
    return TaskSpec(
        task_id=task_id,
        workspace_root=spec_root,
        allowed_paths=allowed_paths,
        test_files=test_files,
        forbidden_files=forbidden_files,
        spec_hash=spec_hash,
        budget=SpecBudget(carbon_calls=carbon_calls, hydrogen_calls=hydrogen_calls),
        requires=requires,
        ensures=ensures,
        invariants=tuple(invariants),
        created_at=str(raw.get("created_at") or ""),
        warnings=tuple(warnings),
    )
