"""Business STS: a bounded JSON expression language, with no Python evaluation."""
from .schema import canonical, identifier, need, record

OPERATORS = {
    "ref": 2, "get": 3, "put": 3, "delete": 2, "if": 3, "eq": 2,
    "lt": 2, "le": 2, "add": 2, "sub": 2, "and": 2, "or": 2, "not": 1, "literal": 1,
}
CONTEXT = {"pre", "post", "args", "result", "initial", "action"}


def bounded_data(value, depth=0):
    need(depth <= 12, "Data is too deeply nested")
    if isinstance(value, dict):
        need(len(value) <= 64 and all(isinstance(k, str) and len(k) <= 128 for k in value),
             "Invalid data fields")
        for v in value.values():
            bounded_data(v, depth + 1)
    elif isinstance(value, list):
        need(len(value) <= 64, "Too many array entries")
        for v in value:
            bounded_data(v, depth + 1)
    else:
        need(value is None or type(value) is bool or type(value) is int and abs(value) <= 2**53
             or isinstance(value, str) and len(value) <= 320, "Invalid data scalar")
    return value


def expression(expr, depth=0):
    need(depth <= 12, "Expression is too deeply nested")
    if isinstance(expr, dict):
        need(len(expr) <= 32 and all(len(key) <= 80 for key in expr), "Invalid expression fields")
        for child in expr.values():
            expression(child, depth + 1)
    elif isinstance(expr, list):
        need(bool(expr) and isinstance(expr[0], str) and OPERATORS.get(expr[0]) == len(expr) - 1,
             "Unsupported expression")
        op, *args = expr
        if op == "ref":
            need(isinstance(args[0], str) and args[0] in CONTEXT
                 and isinstance(args[1], str) and len(args[1]) <= 80, "Invalid reference")
        elif op == "literal":
            bounded_data(args[0])
        else:
            for child in args:
                expression(child, depth + 1)
    else:
        bounded_data(expr)


def boolean(value):
    need(type(value) is bool, "Expected Boolean expression")
    return value


def evaluate(expr, ctx):
    if isinstance(expr, dict):
        return {k: evaluate(v, ctx) for k, v in expr.items()}
    if not isinstance(expr, list):
        return expr
    op, *args = expr
    if op == "literal":
        return args[0]
    if op == "ref":
        return ctx[args[0]][args[1]] if args[1] else ctx[args[0]]
    if op == "if":
        return evaluate(args[1] if boolean(evaluate(args[0], ctx)) else args[2], ctx)
    if op in ("and", "or"):
        left = boolean(evaluate(args[0], ctx))
        if (op == "and" and not left) or (op == "or" and left):
            return left
        return boolean(evaluate(args[1], ctx))
    values = [evaluate(arg, ctx) for arg in args]
    if op == "eq":
        return canonical(values[0]) == canonical(values[1])
    if op == "not":
        return not boolean(values[0])
    if op in ("get", "put", "delete"):
        mapping, key = values[:2]
        need(isinstance(mapping, dict) and isinstance(key, str), "Expected object and key")
        if op == "get":
            return mapping.get(key, values[2])
        out = mapping.copy()
        if op == "put":
            out[key] = values[2]
        else:
            out.pop(key, None)
        return out
    a, b = values
    need(type(a) is type(b) is int, "Expected integer operands")
    if op == "lt":
        return a < b
    if op == "le":
        return a <= b
    return bounded_data(a + b if op == "add" else a - b)


def trace(value, actions, *, require_domain=True):
    need(isinstance(value, list) and 1 <= len(value) <= 24, "Invalid trace length")
    for item in value:
        record(item, "action args")
        action = item["action"]
        need(identifier(action) and action in actions and isinstance(item["args"], dict), "Unknown action")
        domain = actions[action]
        need(set(item["args"]) == set(domain), "Unexpected arguments")
        for k, v in item["args"].items():
            bounded_data(v)
            if require_domain:
                need(any(canonical(v) == canonical(x) for x in domain[k]), "Value outside case domain")
    need(len(canonical(value)) <= 5 * 1024, "Trace exceeds limit")
    return value


def plan(spec, rule_id):
    keys = "schema_version initial actions reference invariants examples controls min_generated max_steps"
    optional = [key for key in ("scenarios", "comparison", "bindings") if isinstance(spec, dict) and key in spec]
    record(spec, " ".join([keys, *optional]))
    need(spec.get("comparison", "state_and_result") in ("invariants", "state", "state_and_result"),
         "Invalid comparison scope")
    need(type(spec["schema_version"]) is int and spec["schema_version"] in (1, 2), "Invalid STS version")
    need(("bindings" in spec) == (spec["schema_version"] == 2), "STS bindings require version 2")
    need(len(canonical(spec)) <= 64 * 1024 and isinstance(spec["initial"], dict), "Invalid STS size or initial state")
    bounded_data(spec["initial"])
    actions = spec["actions"]
    need(isinstance(actions, dict) and 1 <= len(actions) <= 12, "Invalid actions")
    for key, arguments in actions.items():
        need(identifier(key) and isinstance(arguments, dict) and len(arguments) <= 8, "Invalid action declaration")
        for arg, domain in arguments.items():
            need(identifier(arg) and isinstance(domain, list) and 1 <= len(domain) <= 16, "Invalid argument domain")
            for v in domain:
                bounded_data(v)
    reference = spec["reference"]
    need(isinstance(reference, dict) and set(reference) == set(actions), "Missing reference operation")
    for body in reference.values():
        expression(body)
    limit, minimum = spec["max_steps"], spec["min_generated"]
    need(type(limit) is int and 1 <= limit <= 24 and type(minimum) is int and 1 <= minimum <= 49,
         "Invalid coverage bounds")
    ids = set()
    inv = spec["invariants"]
    need(isinstance(inv, list) and 1 <= len(inv) <= 16, "Invalid invariant count")
    for rule in inv:
        record(rule, "id rule scope phase guard assertion")
        need(identifier(rule["id"]) and rule["id"] not in ids and rule["rule"] == rule_id, "Invalid invariant identity")
        need(rule["scope"] in ("function", "object", "collection", "cross-operation")
             and rule["phase"] in ("pre", "post"), "Invalid invariant scope")
        ids.add(rule["id"])
        expression(rule["guard"])
        expression(rule["assertion"])
    examples, controls = spec["examples"], spec["controls"]
    need(isinstance(examples, list) and 1 <= len(examples) <= 16, "Mandatory boundary examples missing")
    for case in examples:
        need(len(trace(case, actions)) <= limit, "Example exceeds step policy")
    need(isinstance(controls, list) and 1 <= len(controls) <= 3, "Positive and negative controls missing")
    for vector in controls:
        record(vector, "trace expected mutant assertion step")
        n = len(trace(vector["trace"], actions))
        need(n <= limit and type(vector["step"]) is int and 1 <= vector["step"] <= n
             and (vector["assertion"] == "reference" or vector["assertion"] in ids), "Invalid control step or assertion")
        bounded_data(vector["expected"])
        bounded_data(vector["mutant"])
        need(isinstance(vector["expected"], list) and isinstance(vector["mutant"], list)
             and len(vector["expected"]) == len(vector["mutant"]) == n, "Invalid control outputs")
    from .scenarios import expand
    expand(spec.get("scenarios", []), actions, limit)
    return spec
