"""Static Haness spec checks for a unique top-level integer function."""
import ast
from collections import Counter

from . import evidence, smt_prover


def evaluate(root, spec, report):
    names = ("requires", "ensures", "invariants")
    declared = {key: len(spec.get(key, [])) for key in names}
    rows = []
    groups = {}
    for key in names:
        for index, clause in enumerate(spec.get(key, [])):
            row = dict(section=key, index=index, status="UNSUPPORTED")
            rows.append(row)
            if key == "invariants" or not isinstance(clause, dict):
                continue
            target = clause.get("target")
            if isinstance(target, str) and target.isidentifier():
                groups.setdefault(target, []).append((row, clause.get("expr")))

    if groups:
        from .project_runner import inventory_project, tracked_inputs
        files, manifests, _ = inventory_project(root)
        hashes = evidence.snapshot(root, tracked_inputs(root, files, manifests))
        if evidence.digest(hashes) != report.get("evidence", {}).get("source_fingerprint"):
            report["incomplete_reason"] = "STALE_SOURCE"
        else:
            import hashlib
            candidates = {}
            for rel in files:
                if not rel.endswith(".py"):
                    continue
                data = (root / rel).read_bytes()
                if hashlib.sha256(data).hexdigest() != hashes[rel]:
                    report["incomplete_reason"] = "STALE_SOURCE"
                    candidates.clear()
                    break
                try:
                    tree = ast.parse(data)
                except (SyntaxError, ValueError):
                    candidates.clear()
                    break
                for node in tree.body:
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        candidates.setdefault(node.name, []).append((rel, tree, node))
            for name, clauses in groups.items():
                if len(candidates.get(name, [])) == 1:
                    check_target(*candidates[name][0], clauses)

    counts = Counter(row["status"] for row in rows)
    evaluated = counts["PROVEN"] + counts["VIOLATED"] + counts["DOMAIN_CHECKED"]
    status = "NO_SPEC_OBLIGATIONS"
    if rows:
        status = "SPEC_OBLIGATIONS_NOT_EVALUATED"
        if counts["VIOLATED"]:
            status = "VIOLATED"
        elif evaluated:
            status = "PROVEN" if evaluated == len(rows) else "PARTIAL"
    return dict(status=status, declared_counts=declared, total=len(rows), evaluated_count=evaluated,
                domain_checked=counts["DOMAIN_CHECKED"], proven=counts["PROVEN"], violated=counts["VIOLATED"], unsupported=counts["UNSUPPORTED"],
                unverified=counts["UNVERIFIED"], obligations=rows)


def check_target(rel, tree, fn, clauses):
    # Restrict the module to plain definitions. No imports, decorators or rebinding.
    if any(type(node) is not ast.FunctionDef or node.decorator_list for node in tree.body):
        return
    args = fn.args
    if args.defaults or args.kwonlyargs or args.posonlyargs or args.vararg or args.kwarg:
        return
    if any(not isinstance(a.annotation, ast.Name) or a.annotation.id != "int" for a in args.args):
        return
    if len(fn.body) != 1 or not isinstance(fn.body[0], ast.Return):
        return
    allowed = (ast.Name, ast.Load, ast.Constant, ast.BinOp, ast.Add, ast.Sub, ast.UnaryOp,
               ast.USub, ast.UAdd, ast.Compare, ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE,
               ast.And, ast.Or, ast.BoolOp, ast.Not)
    params = [a.arg for a in args.args]
    if "result" in params:
        return
    def valid(expr, names):
        return all(isinstance(n, allowed)
                   and (not isinstance(n, ast.Constant) or type(n.value) in (int, bool))
                   and (not isinstance(n, ast.Name) or n.id in names) for n in ast.walk(expr))

    body = fn.body[0].value
    if body is None or not valid(body, params) or any(isinstance(n, (ast.Compare, ast.BoolOp, ast.Not))
            or isinstance(n, ast.Constant) and type(n.value) is bool for n in ast.walk(body)):
        return
    requires = []
    posts = []
    for row, text in clauses:
        pre = row["section"] == "requires"
        try:
            expr = ast.parse(text, mode="eval").body if isinstance(text, str) else None
        except (ValueError, SyntaxError, RecursionError):
            expr = None
        if expr is None or not valid(expr, params if pre else params + ["result"]):
            if pre:
                return
            continue
        if pre:
            requires.append(ast.unparse(expr))
        else:
            posts.append((row, ast.unparse(expr)))
    domain = " and ".join(f"({expr})" for expr in requires) or "True"
    for row, post in posts:
        src = (f"@contract(requires=lambda {', '.join(params)}: {domain}, "
               f"ensures=lambda {', '.join(['result', *params])}: {post})\n{ast.unparse(fn)}")
        proof = smt_prover.prove_source_smt(src, filename=rel)["functions"][0]
        row.update(file=rel, target=fn.name, detail=proof["detail"], status={
            "PROVEN_ALL_X": "PROVEN", "COUNTEREXAMPLE": "VIOLATED",
            "UNVERIFIED": "UNVERIFIED"}.get(proof["status"], "UNSUPPORTED"))
        if proof.get("counterexample"):
            row["symbolic_witness"] = proof["counterexample"]
        if row["status"] in ("PROVEN", "VIOLATED"):
            for pre, _ in clauses:
                if pre["section"] == "requires":
                    pre["status"] = "DOMAIN_CHECKED"
