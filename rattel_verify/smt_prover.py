"""Rattle-mini Level 1: lightweight SMT formal prover (forall x) using Z3.

Translates a safe pure subset of Python `@contract` functions directly from AST
into Z3 formulas (no eval/exec/import of untrusted code).

Verification query per postcondition:
    not (requires(x) => ensures(x, f(x)))
    <=>  requires(x) and not ensures(x, f(x))

- UNSAT   -> PROVEN_ALL_X (mathematically holds for ALL inputs satisfying requires)
- SAT     -> COUNTEREXAMPLE (concrete inputs that violate ensures or divide by zero)
- UNKNOWN -> UNVERIFIED (solver timeout or incomplete; fall back to fuzzing/tests)
- Unsupported syntax/types -> UNSUPPORTED (fail-closed; never reports fake PASS)
"""

from __future__ import annotations

import ast
import hashlib
import time
import threading
from typing import Any

from .contracts import _dotted_name, _is_contract_decorator, is_trivial_predicate_ast

try:
    import z3  # type: ignore[import-untyped]

    _Z3_AVAILABLE = True
except ImportError:
    z3 = None  # type: ignore[assignment]
    _Z3_AVAILABLE = False


_solver_lock = threading.Lock()


class _UnsupportedSMT(Exception):
    """Raised when an AST construct is outside the safe pure SMT subset."""


class UnsupportedFloatSemantics(_UnsupportedSMT):
    """Raised when a function uses IEEE-754 float semantics unsupported by z3.Real."""


def is_z3_available() -> bool:
    return _Z3_AVAILABLE


def z3_version() -> str | None:
    if not _Z3_AVAILABLE:
        return None
    return str(z3.get_version_string())


def _is_bool_sort(expr: Any) -> bool:
    return z3.is_bool(expr)


def _is_real_sort(expr: Any) -> bool:
    return z3.is_real(expr)


def _is_int_sort(expr: Any) -> bool:
    return z3.is_int(expr)


def _coerce_numeric_pair(left: Any, right: Any) -> tuple[Any, Any]:
    if _is_real_sort(left) and _is_int_sort(right):
        return left, z3.ToReal(right)
    if _is_int_sort(left) and _is_real_sort(right):
        return z3.ToReal(left), right
    return left, right


def _make_var(name: str, ann: ast.AST | None) -> Any:
    if ann is None:
        raise _UnsupportedSMT(f"parameter '{name}' lacks a type annotation (expected int, float, or bool)")
    dotted = _dotted_name(ann)
    if dotted == "int":
        return z3.Int(name)
    if dotted == "float":
        raise UnsupportedFloatSemantics("float_semantics")
    if dotted == "bool":
        return z3.Bool(name)
    raise _UnsupportedSMT(f"unsupported annotation '{dotted}' on parameter '{name}'")


def _eval_expr(
    node: ast.AST,
    env: dict[str, Any],
    div_checks: list[tuple[Any, str]],
) -> Any:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool):
            return z3.BoolVal(node.value)
        if isinstance(node.value, int):
            return z3.IntVal(node.value)
        if isinstance(node.value, float):
            raise _UnsupportedSMT("Python float literals are outside the integer model")
        raise _UnsupportedSMT(f"unsupported constant type '{type(node.value).__name__}'")

    if isinstance(node, ast.Name):
        if node.id == "True":
            return z3.BoolVal(True)
        if node.id == "False":
            return z3.BoolVal(False)
        if node.id not in env:
            raise _UnsupportedSMT(f"unknown identifier '{node.id}'")
        return env[node.id]

    if isinstance(node, ast.Tuple):
        return tuple(_eval_expr(elt, env, div_checks) for elt in node.elts)

    if isinstance(node, ast.Subscript):
        target = _eval_expr(node.value, env, div_checks)
        if not isinstance(target, tuple):
            raise _UnsupportedSMT("subscript is only supported on tuple values")
        if not (isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, int) and not isinstance(node.slice.value, bool)):
            raise _UnsupportedSMT("tuple subscript requires a constant int index")
        idx = node.slice.value
        if idx < -len(target) or idx >= len(target):
            raise _UnsupportedSMT(f"tuple index {idx} out of range")
        return target[idx]

    if isinstance(node, ast.UnaryOp):
        operand = _eval_expr(node.operand, env, div_checks)
        if isinstance(node.op, ast.Not):
            if not _is_bool_sort(operand):
                raise _UnsupportedSMT("'not' requires a bool operand")
            return z3.Not(operand)
        if isinstance(node.op, ast.USub):
            return -operand
        if isinstance(node.op, ast.UAdd):
            return operand
        raise _UnsupportedSMT(f"unsupported unary op '{type(node.op).__name__}'")

    if isinstance(node, ast.BinOp):
        left = _eval_expr(node.left, env, div_checks)
        right = _eval_expr(node.right, env, div_checks)
        left, right = _coerce_numeric_pair(left, right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            raise _UnsupportedSMT("Python / produces a float")
        if isinstance(node.op, ast.FloorDiv):
            if not (_is_int_sort(left) and _is_int_sort(right)):
                raise _UnsupportedSMT("'//' is only supported for int operands")
            div_checks.append((right != z3.IntVal(0), "possible floor division by zero"))
            return z3.If(right > 0, left / right, (-left) / (-right))
        if isinstance(node.op, ast.Mod):
            if not (_is_int_sort(left) and _is_int_sort(right)):
                raise _UnsupportedSMT("'%' is only supported for int operands")
            div_checks.append((right != z3.IntVal(0), "possible modulo by zero"))
            return z3.If(right > 0, left % right, -((-left) % (-right)))
        raise _UnsupportedSMT(f"unsupported binary op '{type(node.op).__name__}'")

    if isinstance(node, ast.BoolOp):
        vals = []
        active = z3.BoolVal(True)
        for value in node.values:
            checks = []
            val = _eval_expr(value, env, checks)
            if not _is_bool_sort(val):
                raise _UnsupportedSMT("boolean operator requires bool operands")
            div_checks.extend((z3.Implies(active, check), msg) for check, msg in checks)
            vals.append(val)
            active = z3.And(active, val if isinstance(node.op, ast.And) else z3.Not(val))
        if not all(_is_bool_sort(v) for v in vals):
            raise _UnsupportedSMT("boolean operator requires bool operands")
        if isinstance(node.op, ast.And):
            return z3.And(*vals)
        if isinstance(node.op, ast.Or):
            return z3.Or(*vals)
        raise _UnsupportedSMT(f"unsupported bool op '{type(node.op).__name__}'")

    if isinstance(node, ast.Compare):
        left = _eval_expr(node.left, env, div_checks)
        clauses: list[Any] = []
        for op, comp in zip(node.ops, node.comparators):
            checks = []
            right = _eval_expr(comp, env, checks)
            div_checks.extend((z3.Implies(z3.And(*clauses), check), msg) for check, msg in checks)
            if isinstance(left, tuple) or isinstance(right, tuple):
                raise _UnsupportedSMT("tuple comparison is outside the supported subset")
            l_cmp, r_cmp = _coerce_numeric_pair(left, right)
            if isinstance(op, ast.Eq):
                clauses.append(l_cmp == r_cmp)
            elif isinstance(op, ast.NotEq):
                clauses.append(l_cmp != r_cmp)
            elif isinstance(op, ast.Lt):
                clauses.append(l_cmp < r_cmp)
            elif isinstance(op, ast.LtE):
                clauses.append(l_cmp <= r_cmp)
            elif isinstance(op, ast.Gt):
                clauses.append(l_cmp > r_cmp)
            elif isinstance(op, ast.GtE):
                clauses.append(l_cmp >= r_cmp)
            elif isinstance(op, ast.Is) and isinstance(comp, ast.Constant) and isinstance(comp.value, bool):
                clauses.append(l_cmp == z3.BoolVal(comp.value))
            elif isinstance(op, ast.IsNot) and isinstance(comp, ast.Constant) and isinstance(comp.value, bool):
                clauses.append(l_cmp != z3.BoolVal(comp.value))
            else:
                raise _UnsupportedSMT(f"unsupported comparison op '{type(op).__name__}'")
            left = right
        return clauses[0] if len(clauses) == 1 else z3.And(*clauses)

    if isinstance(node, ast.IfExp):
        cond = _eval_expr(node.test, env, div_checks)
        if not _is_bool_sort(cond):
            raise _UnsupportedSMT("ternary condition must be bool")
        then_checks, else_checks = [], []
        body_v = _eval_expr(node.body, env, then_checks)
        else_v = _eval_expr(node.orelse, env, else_checks)
        div_checks.extend((z3.Implies(cond, check), msg) for check, msg in then_checks)
        div_checks.extend((z3.Implies(z3.Not(cond), check), msg) for check, msg in else_checks)
        if isinstance(body_v, tuple) or isinstance(else_v, tuple):
            if not (isinstance(body_v, tuple) and isinstance(else_v, tuple) and len(body_v) == len(else_v)):
                raise _UnsupportedSMT("tuple branches must have matching lengths")
            return tuple(z3.If(cond, *_coerce_numeric_pair(a, b)) for a, b in zip(body_v, else_v))
        body_v, else_v = _coerce_numeric_pair(body_v, else_v)
        return z3.If(cond, body_v, else_v)

    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        fn_name = node.func.id
        if fn_name in ("min", "max") and len(node.args) == 2 and not node.keywords:
            a = _eval_expr(node.args[0], env, div_checks)
            b = _eval_expr(node.args[1], env, div_checks)
            a, b = _coerce_numeric_pair(a, b)
            return z3.If(a <= b, a, b) if fn_name == "min" else z3.If(a >= b, a, b)
        if fn_name == "abs" and len(node.args) == 1 and not node.keywords:
            x = _eval_expr(node.args[0], env, div_checks)
            zero = z3.RealVal("0") if _is_real_sort(x) else z3.IntVal(0)
            return z3.If(x >= zero, x, -x)
        raise _UnsupportedSMT(f"unsupported function call '{fn_name}()'")

    raise _UnsupportedSMT(f"unsupported AST expression '{type(node).__name__}'")


def _exec_stmts(
    stmts: list[ast.stmt],
    env: dict[str, Any],
    div_checks: list[tuple[Any, str]],
    branches=None, path=None,
) -> Any | None:
    """Symbolically execute a straight-line/branching pure function body and return its result expression."""
    local_env = dict(env)
    for idx, stmt in enumerate(stmts):
        if idx == 0 and isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
            continue
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            local_env[stmt.targets[0].id] = _eval_expr(stmt.value, local_env, div_checks)
            continue
        if isinstance(stmt, ast.Return):
            if stmt.value is None:
                raise _UnsupportedSMT("bare 'return' without value is not supported")
            return _eval_expr(stmt.value, local_env, div_checks)
        if isinstance(stmt, ast.If):
            cond = _eval_expr(stmt.test, local_env, div_checks)
            if not _is_bool_sort(cond):
                raise _UnsupportedSMT("if condition must be bool")
            then_div: list[tuple[Any, str]] = []
            else_div: list[tuple[Any, str]] = []
            prefix = z3.BoolVal(True) if path is None else path
            if branches is not None:
                branches.extend([(stmt.lineno, "then", z3.And(prefix,cond)), (stmt.lineno, "else", z3.And(prefix,z3.Not(cond)))])
            then_val = _exec_stmts(stmt.body, local_env, then_div, branches, z3.And(prefix,cond))
            remaining = stmts[idx + 1 :]
            if stmt.orelse:
                else_val = _exec_stmts(stmt.orelse, local_env, else_div, branches, z3.And(prefix,z3.Not(cond)))
            elif remaining:
                else_val = _exec_stmts(remaining, local_env, else_div, branches, z3.And(prefix,z3.Not(cond)))
            else:
                raise _UnsupportedSMT("if branch does not return on all paths")
            if then_val is None or else_val is None:
                raise _UnsupportedSMT("if/else branch must return a value on all paths")
            for check, msg in then_div:
                div_checks.append((z3.Implies(cond, check), msg))
            for check, msg in else_div:
                div_checks.append((z3.Implies(z3.Not(cond), check), msg))
            if isinstance(then_val, tuple) or isinstance(else_val, tuple):
                if not (isinstance(then_val, tuple) and isinstance(else_val, tuple) and len(then_val) == len(else_val)):
                    raise _UnsupportedSMT("tuple branches must have matching lengths")
                return tuple(z3.If(cond, *_coerce_numeric_pair(a, b)) for a, b in zip(then_val, else_val))
            then_val, else_val = _coerce_numeric_pair(then_val, else_val)
            return z3.If(cond, then_val, else_val)
        raise _UnsupportedSMT(f"unsupported statement '{type(stmt).__name__}'")
    return None


def _extract_predicates(call: ast.Call, arg_name: str) -> list[ast.Lambda]:
    lambdas: list[ast.Lambda] = []
    for kw in call.keywords:
        if kw.arg != arg_name:
            continue
        if arg_name == "requires" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
            continue
        entries: list[ast.AST]
        if isinstance(kw.value, (ast.List, ast.Tuple)):
            if (
                len(kw.value.elts) == 2
                and isinstance(kw.value.elts[0], ast.Lambda)
                and isinstance(kw.value.elts[1], ast.Constant)
                and isinstance(kw.value.elts[1].value, str)
            ):
                entries = [kw.value.elts[0]]
            else:
                entries = list(kw.value.elts)
        else:
            entries = [kw.value]

        for entry in entries:
            target = entry
            if (
                isinstance(entry, ast.Tuple)
                and len(entry.elts) == 2
                and isinstance(entry.elts[1], ast.Constant)
                and isinstance(entry.elts[1].value, str)
            ):
                target = entry.elts[0]
            if not isinstance(target, ast.Lambda):
                raise _UnsupportedSMT(f"'{arg_name}' predicate must be a lambda")
            lambdas.append(target)
    return lambdas


def _format_model(model: Any, param_vars: dict[str, Any], result_expr: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    for name, var in param_vars.items():
        val = model.eval(var, model_completion=True)
        out[name] = str(val)
    if isinstance(result_expr, tuple):
        out["result"] = "(" + ", ".join(str(model.eval(e, model_completion=True)) for e in result_expr) + ")"
    else:
        out["result"] = str(model.eval(result_expr, model_completion=True))
    return out


def _prove_function(
    fn_node: ast.FunctionDef,
    contract_call: ast.Call,
    timeout_ms: int,
) -> dict[str, Any]:
    start = time.perf_counter()
    base: dict[str, Any] = {
        "function": fn_node.name,
        "lineno": fn_node.lineno,
        "status": "UNSUPPORTED",
        "detail": "",
        "counterexample": None,
        "elapsed_ms": 0.0,
    }
    try:
        if any(isinstance(n, ast.Name) and n.id == "float" for n in ast.walk(fn_node)):
            raise UnsupportedFloatSemantics("float_semantics")
        if fn_node.args.posonlyargs or fn_node.args.kwonlyargs or fn_node.args.vararg or fn_node.args.kwarg or fn_node.args.defaults or fn_node.args.kw_defaults:
            raise _UnsupportedSMT("varargs/kwargs/default arguments are not supported")

        for stmt in fn_node.body:
            for part in ast.walk(stmt):
                if isinstance(part, ast.stmt) and not isinstance(part, (ast.Assign, ast.Return, ast.If, ast.Expr)):
                    raise _UnsupportedSMT(f"unsupported statement {type(part).__name__}")
                if isinstance(part, ast.expr) and not isinstance(part, (ast.Constant, ast.Name, ast.Tuple,
                        ast.Subscript, ast.UnaryOp, ast.BinOp, ast.BoolOp, ast.Compare, ast.IfExp, ast.Call)):
                    raise _UnsupportedSMT(f"unsupported expression {type(part).__name__}")
                if isinstance(part, ast.Call) and not (isinstance(part.func, ast.Name) and part.func.id in ("min","max","abs")):
                    raise _UnsupportedSMT("unsupported function call")
        ensures_lambdas = _extract_predicates(contract_call, "ensures")
        if not ensures_lambdas:
            raise _UnsupportedSMT("function has no 'ensures' postcondition to prove")
        requires_lambdas = _extract_predicates(contract_call, "requires")

        # Anti-trivial gate: block vacuous/tautological contracts before calling Z3.
        req_has_false = any(
            isinstance(lam.body, ast.Constant) and bool(lam.body.value) is False
            for lam in requires_lambdas
        )
        if req_has_false:
            base["status"] = "UNSUPPORTED"
            base["detail"] = "trivial_requires_false"
            base["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
            return base
        req_all_trivial = bool(requires_lambdas) and all(is_trivial_predicate_ast(lam) for lam in requires_lambdas)
        ens_all_trivial = all(is_trivial_predicate_ast(lam) for lam in ensures_lambdas)
        ens_any_trivial = any(is_trivial_predicate_ast(lam) for lam in ensures_lambdas)
        if ens_all_trivial and (req_all_trivial or not requires_lambdas):
            base["status"] = "UNSUPPORTED"
            base["detail"] = "trivial_contract"
            base["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
            return base
        if ens_any_trivial:
            base["status"] = "UNSUPPORTED"
            base["detail"] = "trivial_ensures"
            base["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
            return base

        param_vars: dict[str, Any] = {}
        for arg in fn_node.args.args:
            param_vars[arg.arg] = _make_var(arg.arg, arg.annotation)

        if len(fn_node.decorator_list) != 1 or "result" in param_vars:
            raise _UnsupportedSMT("extra decorators or reserved parameter result")
        if contract_call.args or any(k.arg not in ("requires", "ensures", "forbids") for k in contract_call.keywords):
            raise _UnsupportedSMT("unsupported contract argument")
        for lam in (*requires_lambdas, *ensures_lambdas):
            allowed = set(param_vars)
            if lam in ensures_lambdas:
                allowed.add("result")
            if any(arg.arg not in allowed for arg in lam.args.args) or lam.args.defaults or lam.args.kwonlyargs or lam.args.posonlyargs or lam.args.vararg or lam.args.kwarg:
                raise _UnsupportedSMT("unsupported predicate signature")
            bound = {a.arg for a in lam.args.args}
            if any(isinstance(n, ast.Name) and n.id in allowed - bound for n in ast.walk(lam.body)):
                raise _UnsupportedSMT("predicate captures a free variable")
        div_checks: list[tuple[Any, str]] = []
        req_formulas: list[Any] = []
        for lam in requires_lambdas:
            pred = _eval_expr(lam.body, param_vars, div_checks)
            if not _is_bool_sort(pred):
                raise _UnsupportedSMT("requires predicate must evaluate to bool")
            req_formulas.append(pred)

        body_div_checks: list[tuple[Any, str]] = []
        branches = []
        result_expr = _exec_stmts(fn_node.body, param_vars, body_div_checks, branches)
        if result_expr is None:
            raise _UnsupportedSMT("function does not return a value on all paths")

        ens_env = dict(param_vars)
        ens_env["result"] = result_expr
        ens_formulas: list[Any] = []
        for lam in ensures_lambdas:
            pred = _eval_expr(lam.body, ens_env, div_checks)
            if not _is_bool_sort(pred):
                raise _UnsupportedSMT("ensures predicate must evaluate to bool")
            ens_formulas.append(pred)

        pre_cond = z3.And(*req_formulas) if req_formulas else z3.BoolVal(True)

        domain_solver = z3.Solver()
        domain_solver.set("timeout", timeout_ms)
        domain_solver.add(pre_cond)
        domain_result = domain_solver.check()
        if domain_result != z3.sat:
            base["status"] = "UNVERIFIED" if domain_result == z3.unknown else "UNSUPPORTED"
            base["detail"] = "domain_unknown" if domain_result == z3.unknown else "unsatisfiable_precondition"
            base["solver_result"] = str(domain_result)
            base["adequacy"] = {"classification": "solver", "query": "precondition_satisfiable"}
            return base

        # Vary the output independently of the implementation. An output constraint
        # that holds for every possible output conveys no behavioral information.
        def independent_output(expr):
            if isinstance(expr, tuple):
                return tuple(independent_output(part) for part in expr)
            return z3.FreshConst(expr.sort(), prefix="rattel_output")

        alt = independent_output(result_expr)
        alternate = dict(param_vars, result=alt)
        alternate_checks = []
        post = z3.And(*[_eval_expr(l.body, alternate, alternate_checks) for l in ensures_lambdas])
        if alternate_checks:
            raise _UnsupportedSMT("adequacy requires total output predicates")
        domain_solver.push()
        domain_solver.add(z3.Not(post))
        adequacy_result = domain_solver.check()
        if adequacy_result == z3.unknown:
            base.update(status="UNVERIFIED", detail="adequacy_unknown", solver_result="unknown")
            return base
        tautology = adequacy_result == z3.unsat
        domain_solver.pop()
        if tautology:
            base.update(status="UNSUPPORTED", detail="tautological_postcondition",
                        solver_result="unsat", adequacy={"classification":"solver","query":"arbitrary_output_violates_ensures"})
            return base
        domain_solver.push()
        domain_solver.add(post)
        contradiction = domain_solver.check() == z3.unsat
        domain_solver.pop()
        mutations = []
        values = []
        if not isinstance(alt, tuple):
            values = [0, 1, -1] if _is_int_sort(alt) else [True, False]
        for value in values:
            domain_solver.push()
            domain_solver.add(alt == value, z3.Not(post))
            killed = domain_solver.check()
            domain_solver.pop()
            if killed == z3.unsat:
                mutations.append({"return":value, "assessment":"contract_accepts_constant"})
        base["adequacy"] = {"contradictory_postconditions": contradiction,
                            "constant_mutations": mutations, "weakness_classification":"heuristic"}
        unreachable = []
        for line, arm, reachable in branches[:64]:
            domain_solver.push()
            domain_solver.add(reachable)
            if domain_solver.check() == z3.unsat:
                unreachable.append({"line":line,"arm":arm})
            domain_solver.pop()
        base.setdefault("adequacy", {})["unreachable_branches"] = unreachable

        # Check division-by-zero safety obligations first.
        for check_expr, msg in (*div_checks, *body_div_checks):
            s = z3.Solver()
            s.set("timeout", timeout_ms)
            s.add(pre_cond)
            s.add(z3.Not(check_expr))
            verdict = s.check()
            if verdict == z3.sat:
                ce = _format_model(s.model(), param_vars, result_expr)
                base["status"] = "COUNTEREXAMPLE"
                base["detail"] = f"Counterexample found ({msg}): {ce}"
                base["obligation"] = "division_safety"
                ce.pop("result", None)
                base["counterexample"] = ce
                base["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
                return base
            if verdict == z3.unknown:
                base["status"] = "UNVERIFIED"
                base["detail"] = f"Z3 returned unknown while checking {msg}: {s.reason_unknown()}"
                base["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
                return base

        # Prove: forall x. requires(x) => ensures(x, f(x))
        # Check negation: exists x. requires(x) and not ensures(x, f(x))
        solver = z3.Solver()
        solver.set("timeout", timeout_ms)
        solver.add(pre_cond)
        solver.add(z3.Not(z3.And(*ens_formulas)))
        verdict = solver.check()
        if verdict == z3.unsat:
            base["status"] = "PROVEN_ALL_X"
            base["detail"] = (
                f"Z3 proved {len(ens_formulas)} postcondition(s) for ALL inputs satisfying "
                f"{len(req_formulas)} precondition(s) (UNSAT)."
            )
        elif verdict == z3.sat:
            base["obligation"] = "postcondition"
            ce = _format_model(solver.model(), param_vars, result_expr)
            base["status"] = "COUNTEREXAMPLE"
            base["detail"] = f"Z3 found counterexample violating postcondition: {ce}"
            base["counterexample"] = ce
        else:
            base["status"] = "UNVERIFIED"
            base["detail"] = f"Z3 returned unknown: {solver.reason_unknown()}"
    except (_UnsupportedSMT, z3.Z3Exception, TypeError) as exc:
        base["status"] = "UNSUPPORTED"
        base["detail"] = str(exc)

    base["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
    return base


def prove_source_smt(
    source: str,
    filename: str = "<snippet>",
    *,
    timeout_ms: int = 2000,
    trusted_replay: bool = False,
) -> dict[str, Any]:
    """Run lightweight Z3 forall-x proofs on all @contract functions in Python source."""
    start = time.perf_counter()
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError as exc:
        return {
            "available": is_z3_available(),
            "z3_version": z3_version(),
            "filename": filename,
            "functions": [],
            "proven_count": 0,
            "counterexample_count": 0,
            "error": f"SyntaxError: {exc.msg}",
            "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
        }

    # Conservative across scopes: a binding anywhere may shadow a modeled builtin.
    shadowed = set()
    for binding in ast.walk(tree):
        if isinstance(binding, ast.Name) and isinstance(binding.ctx, (ast.Store, ast.Del)):
            shadowed.add(binding.id)
        elif isinstance(binding, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            shadowed.add(binding.name)
        elif isinstance(binding, ast.alias):
            shadowed.add(binding.asname or binding.name.split(".")[0])
        elif isinstance(binding, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
            shadowed.add(binding.name)
        elif isinstance(binding, ast.MatchMapping):
            shadowed.add(binding.rest)
    # Only imports from the contract package and undecorated, inert definitions
    # are modeled at module load. Any other initializer can change bindings.
    def inert_module_statement(stmt):
        if isinstance(stmt, ast.ImportFrom):
            return stmt.level == 0 and stmt.module in ("rattel_verify", "rattel_verify.contracts", "__future__") and all(
                a.name in ("contract", "annotations") and not a.asname for a in stmt.names)
        if isinstance(stmt, ast.Expr):
            return isinstance(stmt.value, ast.Constant)
        if isinstance(stmt, ast.Pass):
            return True
        if not isinstance(stmt, ast.FunctionDef):
            return False
        if any(not _is_contract_decorator(dec) for dec in stmt.decorator_list):
            return False
        # Only lambda bodies are delayed until the predicate is called. A
        # predicate factory or a decorator argument may execute at definition time.
        for dec in stmt.decorator_list:
            if not isinstance(dec, ast.Call) or dec.args:
                return False
            for kw in dec.keywords:
                if any(isinstance(n, (ast.NamedExpr, ast.Await, ast.Yield, ast.YieldFrom,
                                      ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp))
                       for n in ast.walk(kw.value)):
                    return False
                if isinstance(kw.value, ast.Lambda):
                    if kw.value.args.defaults or any(kw.value.args.kw_defaults):
                        return False
                elif not isinstance(kw.value, (ast.Tuple, ast.List, ast.Constant, ast.Name)):
                    return False
        if stmt.args.defaults or any(stmt.args.kw_defaults):
            return False
        return not any(isinstance(n, (ast.Call, ast.NamedExpr, ast.Await))
                       for a in [stmt.returns, *(arg.annotation for arg in stmt.args.args)]
                       if a for n in ast.walk(a))

    unsafe_initialization = not all(inert_module_statement(stmt) for stmt in tree.body)
    results: list[dict[str, Any]] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            matched = _is_contract_decorator(dec)
            if matched is not None:
                started = time.perf_counter()
                bindings = shadowed | {n.arg for n in ast.walk(node) if isinstance(n, ast.arg)}
                calls = {n.func.id for n in ast.walk(node) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
                if len(node.decorator_list) != 1 or getattr(node, "type_params", None):
                    results.append(dict(function=node.name, lineno=node.lineno, status="UNSUPPORTED",
                                        detail="unmodeled decorator composition or generic binding",
                                        counterexample=None, elapsed_ms=0))
                elif isinstance(node, ast.AsyncFunctionDef):
                    results.append(dict(function=node.name, lineno=node.lineno, status="UNSUPPORTED",
                                        detail="async contract not modeled", counterexample=None, elapsed_ms=0))
                elif calls & {"min", "max", "abs"} and ("*" in bindings or bindings & calls & {"min", "max", "abs"}):
                    results.append(dict(function=node.name, lineno=node.lineno, status="UNSUPPORTED",
                                        detail="shadowed builtin", counterexample=None, elapsed_ms=0))
                elif node not in tree.body or unsafe_initialization:
                    results.append(dict(function=node.name, lineno=node.lineno, status="UNSUPPORTED",
                                        detail="unmodeled module initialization or nested binding",
                                        counterexample=None, elapsed_ms=0))
                elif not is_z3_available():
                    results.append(dict(function=node.name, lineno=node.lineno, status="UNVERIFIED",
                                        detail="Missing z3-solver", counterexample=None, elapsed_ms=0))
                else:
                    with _solver_lock:
                        results.append(_prove_function(node, matched, timeout_ms))
                fn = results[-1]
                clauses = {k.arg: ast.unparse(k.value) for k in matched.keywords if k.arg}
                fn.update(identity=f"{filename}:{node.lineno}:{node.name}", input_domain={
                    a.arg: ast.unparse(a.annotation) if a.annotation else None for a in node.args.args},
                    preconditions=clauses.get("requires"), postconditions=clauses.get("ensures"),
                    verified_properties=["postconditions", "modeled division safety"] if fn["status"] == "PROVEN_ALL_X" else [],
                    unsupported_behaviors=[fn["detail"]] if fn["status"] == "UNSUPPORTED" else [],
                    assumptions=["exact builtin int/bool inputs", "unshadowed builtins; pure sequential execution"],
                    limitations=["no IEEE-754 semantics, external state, arbitrary exceptions or total resource guarantees"],
                    source_hash=hashlib.sha256(source.encode()).hexdigest(),
                    contract_hash=hashlib.sha256(ast.dump(matched).encode()).hexdigest(),
                    solver_version=z3_version(), translator_version="rattel-python-int/2",
                    elapsed_ms=round(1000 * (time.perf_counter() - started), 3))
                fn.setdefault("solver_result", {"PROVEN_ALL_X": "unsat", "COUNTEREXAMPLE": "sat"}.get(
                    fn["status"], "unknown" if fn["status"] == "UNVERIFIED" and is_z3_available() else "not_decided"))
                if fn["counterexample"] is not None:
                    from .witness import replay
                    fn["replay"] = replay(source, node, fn, trusted=trusted_replay)
                break

    proven = sum(1 for r in results if r["status"] == "PROVEN_ALL_X")
    ces = sum(1 for r in results if r["status"] == "COUNTEREXAMPLE")
    return {
        "available": is_z3_available(),
        "z3_version": z3_version(),
        "filename": filename,
        "functions": results,
        "proven_count": proven,
        "counterexample_count": ces,
        "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
    }

def proof_summary(functions, *, available, error=False):
    counts = {key: 0 for key in ("PROVEN_ALL_X", "COUNTEREXAMPLE", "UNVERIFIED", "UNSUPPORTED")}
    for fn in functions:
        counts[fn["status"]] += 1
    if counts["COUNTEREXAMPLE"]:
        status = "COUNTEREXAMPLE"
    elif not available:
        status = "UNAVAILABLE"
    elif error or counts["UNVERIFIED"] or counts["UNSUPPORTED"]:
        status = "INCOMPLETE"
    elif functions:
        status = "PROVEN_ALL_X"
    else:
        status = "NO_CONTRACTS"
    return dict(status=status, counts=counts)
