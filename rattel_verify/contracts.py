"""Rattle-style `@contract` runtime guard and static AST Negative-Space prover."""

from __future__ import annotations

import ast
import functools
import inspect
import sys
import threading
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Callable, Iterable

ALLOWED_FORBIDS = frozenset({"network", "subprocess", "filesystem_write", "eval"})

_ACTIVE_FORBIDS: ContextVar[frozenset[str]] = ContextVar("_ACTIVE_FORBIDS", default=frozenset())
_AUDIT_LOCK = threading.Lock()
_AUDIT_INSTALLED = False

_FORBIDDEN_IMPORTS: dict[str, set[str]] = {
    "network": {"socket", "urllib", "http.client", "http", "requests", "httpx", "aiohttp"},
    "subprocess": {"subprocess"},
}

_FORBIDDEN_CALL_ATTRS: dict[str, set[str]] = {
    "network": {"socket.socket", "socket.create_connection", "urllib.request.urlopen", "requests.get", "requests.post", "httpx.get", "httpx.post"},
    "subprocess": {"os.system", "os.popen", "subprocess.run", "subprocess.Popen", "subprocess.call", "subprocess.check_output"},
    "filesystem_write": {"os.remove", "os.unlink", "os.rmdir", "shutil.rmtree", "os.rename", "os.replace"},
    "eval": {"eval", "exec", "compile"},
}

_FORBIDDEN_METHODS: dict[str, set[str]] = {
    "filesystem_write": {"write_text", "write_bytes", "unlink", "rmdir"},
}


class ContractViolationError(AssertionError):
    """Raised when a runtime requires/ensures/forbids contract is violated."""


class StaticContractError(Exception):
    """Raised when static AST verification fails for contract invariants."""


def _audit_hook(event: str, args: tuple[Any, ...]) -> None:
    active = _ACTIVE_FORBIDS.get()
    if not active:
        return

    if "network" in active and event.startswith("socket."):
        raise ContractViolationError(f"Negative-Space violation: forbidden capability 'network' triggered ({event}).")

    if "subprocess" in active and event in ("subprocess.Popen", "os.system"):
        raise ContractViolationError(f"Negative-Space violation: forbidden capability 'subprocess' triggered ({event}).")

    if "filesystem_write" in active:
        if event == "open" and len(args) >= 2:
            mode = args[1]
            if isinstance(mode, str) and any(flag in mode for flag in ("w", "a", "x", "+")):
                raise ContractViolationError(
                    f"Negative-Space violation: forbidden capability 'filesystem_write' triggered (open mode='{mode}')."
                )
        elif event in ("os.remove", "os.unlink", "os.rmdir", "os.rename", "os.truncate"):
            raise ContractViolationError(
                f"Negative-Space violation: forbidden capability 'filesystem_write' triggered ({event})."
            )

    if "eval" in active and event in ("exec", "compile"):
        raise ContractViolationError(f"Negative-Space violation: forbidden capability 'eval' triggered ({event}).")


def _ensure_audit_hook() -> None:
    global _AUDIT_INSTALLED
    if _AUDIT_INSTALLED:
        return
    with _AUDIT_LOCK:
        if not _AUDIT_INSTALLED:
            sys.addaudithook(_audit_hook)
            _AUDIT_INSTALLED = True


def _normalize_predicates(preds: Any) -> list[tuple[Callable[..., Any], str]]:
    if preds is None:
        return []
    items = preds if isinstance(preds, (list, tuple)) and not (
        len(preds) == 2 and callable(preds[0]) and isinstance(preds[1], str)
    ) else [preds]
    normalized: list[tuple[Callable[..., Any], str]] = []
    for idx, entry in enumerate(items, start=1):
        if isinstance(entry, tuple) and len(entry) == 2 and callable(entry[0]) and isinstance(entry[1], str):
            normalized.append((entry[0], entry[1]))
        elif callable(entry):
            label = getattr(entry, "__name__", f"predicate_{idx}")
            normalized.append((entry, label))
        else:
            raise TypeError(f"Contract predicate must be callable or (callable, message), got {type(entry).__name__}.")
    return normalized


def _call_requires_predicate(pred: Callable[..., Any], bound_args: dict[str, Any]) -> bool:
    sig = inspect.signature(pred)
    params = list(sig.parameters.values())
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params):
        return bool(pred(**bound_args))
    if len(params) == 1 and params[0].name not in bound_args and len(bound_args) == 1:
        return bool(pred(next(iter(bound_args.values()))))
    call_kwargs = {p.name: bound_args[p.name] for p in params if p.name in bound_args}
    return bool(pred(**call_kwargs))


def _call_ensures_predicate(pred: Callable[..., Any], result: Any, bound_args: dict[str, Any]) -> bool:
    sig = inspect.signature(pred)
    params = list(sig.parameters.values())
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params):
        return bool(pred(result=result, **bound_args))
    names = [p.name for p in params]
    if len(params) == 1 and names[0] not in bound_args:
        return bool(pred(result))
    call_kwargs: dict[str, Any] = {}
    for p in params:
        if p.name == "result":
            call_kwargs["result"] = result
        elif p.name in bound_args:
            call_kwargs[p.name] = bound_args[p.name]
    return bool(pred(**call_kwargs))


def contract(
    *,
    requires: Any = None,
    ensures: Any = None,
    forbids: Iterable[str] = (),
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Attach Rattle-inspired requires/ensures/forbids contracts to a function."""
    forbids_set = frozenset(forbids)
    unknown = forbids_set - ALLOWED_FORBIDS
    if unknown:
        raise ValueError(f"Unknown forbids capabilities: {sorted(unknown)}. Allowed: {sorted(ALLOWED_FORBIDS)}")

    req_list = _normalize_predicates(requires)
    ens_list = _normalize_predicates(ensures)
    if not req_list and not ens_list and not forbids_set:
        raise ValueError("Empty @contract() is not allowed; specify requires, ensures, or forbids.")

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        sig = inspect.signature(fn)
        if forbids_set:
            _ensure_audit_hook()

        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            bound = sig.bind(*args, **kwargs)
            bound.apply_defaults()
            arg_map = dict(bound.arguments)

            for idx, (pred, desc) in enumerate(req_list, start=1):
                if not _call_requires_predicate(pred, arg_map):
                    raise ContractViolationError(
                        f"[{fn.__qualname__}] Precondition #{idx} failed ({desc}) with args={arg_map}"
                    )

            token = _ACTIVE_FORBIDS.set(_ACTIVE_FORBIDS.get() | forbids_set) if forbids_set else None
            try:
                result = fn(*args, **kwargs)
            finally:
                if token is not None:
                    _ACTIVE_FORBIDS.reset(token)

            for idx, (pred, desc) in enumerate(ens_list, start=1):
                if not _call_ensures_predicate(pred, result, arg_map):
                    raise ContractViolationError(
                        f"[{fn.__qualname__}] Postcondition #{idx} failed ({desc}) result={result!r} args={arg_map}"
                    )
            return result

        wrapper.__ns_contract__ = {  # type: ignore[attr-defined]
            "requires_count": len(req_list),
            "ensures_count": len(ens_list),
            "forbids": sorted(forbids_set),
        }
        return wrapper

    return decorator


def _dotted_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _dotted_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return None


def _is_contract_decorator(dec: ast.AST) -> ast.Call | None:
    if isinstance(dec, ast.Call):
        name = _dotted_name(dec.func)
        if name == "contract" or (name and name.endswith(".contract")):
            return dec
    elif isinstance(dec, ast.Name) and dec.id == "contract":
        return ast.Call(func=dec, args=[], keywords=[])
    return None


def _extract_forbids_from_decorator(call: ast.Call) -> list[str]:
    forbids: list[str] = []
    for kw in call.keywords:
        if kw.arg == "forbids" and isinstance(kw.value, (ast.Tuple, ast.List, ast.Set)):
            for elt in kw.value.elts:
                if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                    forbids.append(elt.value)
    return forbids


def _is_write_open_call(node: ast.Call) -> bool:
    name = _dotted_name(node.func)
    if name not in ("open", "builtins.open"):
        return False
    mode_node: ast.AST | None = None
    if len(node.args) >= 2:
        mode_node = node.args[1]
    for kw in node.keywords:
        if kw.arg == "mode":
            mode_node = kw.value
    if isinstance(mode_node, ast.Constant) and isinstance(mode_node.value, str):
        return any(flag in mode_node.value for flag in ("w", "a", "x", "+"))
    return False


def _scan_body_for_capability_violations(
    fn_node: ast.FunctionDef | ast.AsyncFunctionDef,
    forbids: list[str],
    filename: str,
) -> list[dict[str, Any]]:
    violations: list[dict[str, Any]] = []
    forbid_set = set(forbids)
    for node in ast.walk(fn_node):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                for cap, mods in _FORBIDDEN_IMPORTS.items():
                    if cap in forbid_set and (alias.name in mods or root_mod in mods):
                        violations.append({
                            "file": filename,
                            "function": fn_node.name,
                            "lineno": node.lineno,
                            "capability": cap,
                            "rule": "forbidden_import",
                            "message": f"Function '{fn_node.name}' forbids '{cap}' but imports '{alias.name}'.",
                        })
        elif isinstance(node, ast.ImportFrom) and node.module:
            root_mod = node.module.split(".")[0]
            for cap, mods in _FORBIDDEN_IMPORTS.items():
                if cap in forbid_set and (node.module in mods or root_mod in mods):
                    violations.append({
                        "file": filename,
                        "function": fn_node.name,
                        "lineno": node.lineno,
                        "capability": cap,
                        "rule": "forbidden_import_from",
                        "message": f"Function '{fn_node.name}' forbids '{cap}' but imports from '{node.module}'.",
                    })
        elif isinstance(node, ast.Call):
            dotted = _dotted_name(node.func)
            if dotted:
                for cap, targets in _FORBIDDEN_CALL_ATTRS.items():
                    if cap in forbid_set and dotted in targets:
                        violations.append({
                            "file": filename,
                            "function": fn_node.name,
                            "lineno": node.lineno,
                            "capability": cap,
                            "rule": "forbidden_call",
                            "message": f"Function '{fn_node.name}' forbids '{cap}' but calls '{dotted}()'.",
                        })
            if isinstance(node.func, ast.Attribute):
                for cap, methods in _FORBIDDEN_METHODS.items():
                    if cap in forbid_set and node.func.attr in methods:
                        violations.append({
                            "file": filename,
                            "function": fn_node.name,
                            "lineno": node.lineno,
                            "capability": cap,
                            "rule": "forbidden_method",
                            "message": f"Function '{fn_node.name}' forbids '{cap}' but calls '.{node.func.attr}()'.",
                        })
            if "filesystem_write" in forbid_set and _is_write_open_call(node):
                violations.append({
                    "file": filename,
                    "function": fn_node.name,
                    "lineno": node.lineno,
                    "capability": "filesystem_write",
                    "rule": "forbidden_open_write",
                    "message": f"Function '{fn_node.name}' forbids 'filesystem_write' but calls open() in write mode.",
                })
    return violations


def _scan_module_level_imports(tree: ast.Module) -> dict[str, set[str]]:
    """Map imported local aliases (e.g. 'socket') to capability tags if imported at module level."""
    alias_caps: dict[str, set[str]] = {}
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                local = alias.asname or alias.name.split(".")[0]
                root_mod = alias.name.split(".")[0]
                for cap, mods in _FORBIDDEN_IMPORTS.items():
                    if alias.name in mods or root_mod in mods:
                        alias_caps.setdefault(local, set()).add(cap)
        elif isinstance(node, ast.ImportFrom) and node.module:
            root_mod = node.module.split(".")[0]
            for cap, mods in _FORBIDDEN_IMPORTS.items():
                if node.module in mods or root_mod in mods:
                    for alias in node.names:
                        local = alias.asname or alias.name
                        alias_caps.setdefault(local, set()).add(cap)
    return alias_caps


def verify_source_contracts_ast(source: str, filename: str = "<snippet>") -> dict[str, Any]:
    """Statically analyze Python source code for Rattle-style @contract proofs and violations."""
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError as exc:
        return {
            "file": filename,
            "syntax_valid": False,
            "passed": False,
            "functions": [],
            "violations": [
                {
                    "file": filename,
                    "function": "<module>",
                    "lineno": exc.lineno or 1,
                    "capability": "syntax",
                    "rule": "syntax_error",
                    "message": f"SyntaxError: {exc.msg}",
                }
            ],
        }

    module_import_caps = _scan_module_level_imports(tree)
    functions: list[dict[str, Any]] = []
    all_violations: list[dict[str, Any]] = []

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        contract_call: ast.Call | None = None
        for dec in node.decorator_list:
            matched = _is_contract_decorator(dec)
            if matched is not None:
                contract_call = matched
                break
        if contract_call is None:
            continue

        kw_names = {kw.arg for kw in contract_call.keywords if kw.arg}
        has_requires = "requires" in kw_names
        has_ensures = "ensures" in kw_names
        forbids = _extract_forbids_from_decorator(contract_call)
        fn_violations: list[dict[str, Any]] = []

        if not has_requires and not has_ensures and not forbids:
            fn_violations.append({
                "file": filename,
                "function": node.name,
                "lineno": node.lineno,
                "capability": "contract",
                "rule": "empty_contract",
                "message": f"Function '{node.name}' has an empty @contract() with no requires, ensures, or forbids.",
            })

        unknown_caps = sorted(set(forbids) - ALLOWED_FORBIDS)
        for cap in unknown_caps:
            fn_violations.append({
                "file": filename,
                "function": node.name,
                "lineno": node.lineno,
                "capability": cap,
                "rule": "unknown_capability",
                "message": f"Function '{node.name}' lists unknown forbid capability '{cap}'.",
            })

        fn_violations.extend(_scan_body_for_capability_violations(node, forbids, filename))

        # Check usage of module-level forbidden imports inside this function body.
        forbid_set = set(forbids)
        for child in ast.walk(node):
            if isinstance(child, ast.Name) and child.id in module_import_caps:
                for cap in module_import_caps[child.id]:
                    if cap in forbid_set:
                        already = any(
                            v["lineno"] == child.lineno and v["capability"] == cap for v in fn_violations
                        )
                        if not already:
                            fn_violations.append({
                                "file": filename,
                                "function": node.name,
                                "lineno": child.lineno,
                                "capability": cap,
                                "rule": "forbidden_module_usage",
                                "message": (
                                    f"Function '{fn_node_name(node)}' forbids '{cap}' "
                                    f"but references module alias '{child.id}'."
                                ),
                            })

        proofs: dict[str, str] = {}
        violated_caps = {v["capability"] for v in fn_violations}
        for cap in sorted(ALLOWED_FORBIDS):
            if cap not in forbid_set:
                proofs[cap] = "NOT_CONSTRAINED"
            elif cap in violated_caps:
                proofs[cap] = "VIOLATION"
            else:
                proofs[cap] = "PROVEN_ABSENT"

        functions.append({
            "name": node.name,
            "lineno": node.lineno,
            "has_requires": has_requires,
            "has_ensures": has_ensures,
            "forbids": forbids,
            "capability_proofs": proofs,
            "passed": len(fn_violations) == 0,
            "violation_count": len(fn_violations),
        })
        all_violations.extend(fn_violations)

    return {
        "file": filename,
        "syntax_valid": True,
        "passed": len(all_violations) == 0,
        "functions": functions,
        "violations": all_violations,
    }


def fn_node_name(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    return node.name


def verify_file_contracts_ast(file_path: Path) -> list[dict[str, Any]]:
    """Verify a Python file on disk and return its list of violation dicts."""
    source = file_path.read_text(encoding="utf-8", errors="replace")
    report = verify_source_contracts_ast(source, filename=str(file_path))
    return report["violations"]


def _collect_contracted_functions(source: str) -> set[str]:
    tree = ast.parse(source)
    result: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if any(_is_contract_decorator(dec) is not None for dec in node.decorator_list):
                result.add(node.name)
    return result


def check_contract_regression(old_source: str, new_source: str) -> list[str]:
    """Detect if any function previously guarded by @contract had its contract stripped."""
    try:
        old_contracted = _collect_contracted_functions(old_source)
        new_contracted = _collect_contracted_functions(new_source)
    except SyntaxError as exc:
        return [f"SyntaxError while checking contract regression: {exc.msg}"]

    stripped = sorted(old_contracted - new_contracted)
    return [
        f"Contract regression: '@contract' was removed from function '{name}'."
        for name in stripped
    ]
