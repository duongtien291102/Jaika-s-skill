"""Build deterministic registry/STS fixtures from the five reviewed synthetic clauses."""
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).parent / "fixture"
APPROVAL = {"state": "APPROVED", "by": "Product Owner · DMS Synthetic Pilot · revision 1"}
CLAUSES = {
    "inventory.nonnegative": "Tồn khả dụng không âm nếu không cho phép bán âm.",
    "inventory.available": "Đặt hàng không vượt tồn kho khả dụng.",
    "inventory.reject.no_effect": "Đặt hàng thất bại giữ nguyên state nghiệp vụ liên quan.",
    "inventory.reserve.idempotency": "Lặp khóa và payload sau thành công trả kết quả cũ, tồn chỉ giảm một lần.",
    "inventory.cancel.once": "Hủy reservation hợp lệ giải phóng đúng số lượng đã giữ, chỉ một lần.",
}


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def write(name, value):
    raw = (json.dumps(value, indent=2, ensure_ascii=True) + "\n").encode()
    (ROOT / name).write_bytes(raw)
    return sha256(raw).hexdigest()


def op(name, *args):
    return [name, *args]


def reserve(key, quantity):
    return {"action": "reserve", "args": {"key": key, "quantity": quantity}}


def cancel(key):
    return {"action": "cancel", "args": {"key": key}}


def observed(available, reservations, accepted, key=None):
    return {"post": {"available": available, "reservations": reservations},
            "result": {"accepted": accepted, "reservation": key if accepted else None}}


def programs():
    stock = op("ref", "pre", "available")
    reservations = op("ref", "pre", "reservations")
    key, quantity = op("ref", "args", "key"), op("ref", "args", "quantity")
    current = op("get", reservations, key, None)
    exists = op("not", op("eq", current, None))
    size = op("get", current, "quantity", 0)
    active = op("get", current, "active", False)
    accepted = {"accepted": True, "reservation": key}
    rejected = {"post": op("ref", "pre", ""), "result": {"accepted": False, "reservation": None}}
    old = {"post": op("ref", "pre", ""), "result": accepted}
    allocated = {
        "post": {"available": op("sub", stock, quantity),
                 "reservations": op("put", reservations, key, {"quantity": quantity, "active": True})},
        "result": accepted,
    }
    released = {
        "post": {"available": op("add", stock, size),
                 "reservations": op("put", reservations, key, {"quantity": size, "active": False})},
        "result": accepted,
    }
    return {
        "reserve": op("if", exists, op("if", op("eq", size, quantity), old, rejected),
                      op("if", op("and", op("lt", 0, quantity), op("le", quantity, stock)), allocated, rejected)),
        "cancel": op("if", op("and", exists, active), released, rejected),
    }


def packs():
    stock = op("ref", "pre", "available")
    remaining = op("ref", "post", "available")
    prior = op("ref", "pre", "reservations")
    key = op("ref", "args", "key")
    ok = op("get", op("ref", "result", ""), "accepted", False)
    holding = {"A": {"quantity": 1, "active": True}}
    released = {"A": {"quantity": 1, "active": False}}
    first = observed(1, holding, True, "A")
    reserve_actions = {"reserve": {"key": ["A", "B"], "quantity": [1, 2, 3]}}
    for rule in list(CLAUSES)[:3]:
        cases = [[reserve("A", n)] for n in (1, 2, 3)]
        too_much = op("lt", stock, op("ref", "args", "quantity"))
        predicates = {
            "inventory.nonnegative": ("collection", True, op("le", 0, remaining),
                                      observed(-1, {}, True, "A")),
            "inventory.available": ("function", too_much, op("not", ok), observed(2, {}, True, "A")),
            "inventory.reject.no_effect": ("object", op("not", ok),
                                           op("eq", op("ref", "pre", ""), op("ref", "post", "")),
                                           observed(1, {}, False)),
        }
        scope, guard, assertion, mutant = predicates[rule]
        yield rule, reserve_actions, cases, scope, guard, assertion, [cases[-1], [observed(2, {}, False)], [mutant], 1], 1

    second = observed(0, holding, True, "A")
    yield ("inventory.reserve.idempotency", {"reserve": {"key": ["A", "B"], "quantity": [1]}},
           [[reserve("A", 1), reserve("A", 1)]], "cross-operation",
           op("not", op("eq", op("get", prior, key, None), None)),
           op("and", ok, op("eq", op("ref", "pre", ""), op("ref", "post", ""))),
           [[reserve("A", 1), reserve("A", 1)], [first, first], [first, second], 2], 6)

    expected_cancel = observed(2, released, True, "A")
    expected_repeat = observed(2, released, False)
    bad_repeat = observed(3, released, False)
    prior_reservation = op("get", prior, key, None)
    yield ("inventory.cancel.once", {"cancel": {"key": ["A"]}},
           [[cancel("A"), cancel("A")]], "cross-operation",
           op("and", op("eq", op("ref", "action", ""), "cancel"), op("not", op("eq", prior_reservation, None))),
           op("eq", remaining, op("if", op("get", prior_reservation, "active", False),
                                  op("add", stock, op("get", prior_reservation, "quantity", 0)), stock)),
           [[cancel("A"), cancel("A")], [expected_cancel, expected_repeat], [expected_cancel, bad_repeat], 2], 6)


def build(fixture="inventory.py", output="registry.json"):
    rules, obligations, pins = [], [], {}
    fixture_hash = sha256((ROOT / fixture).read_bytes()).hexdigest()
    for rule_id, actions, cases, scope, guard, assertion, control, steps in packs():
        rule_name = rule_id.replace(".", "-")
        oracle, spec_file = f"{rule_name}.sts.json", f"{rule_name}.source.json"
        initial = {"available": 2, "reservations": {}}
        if rule_id == "inventory.cancel.once":
            initial = {"available": 1, "reservations": {"A": {"quantity": 1, "active": True}}}
        oracle_hash = write(oracle, {
            "schema_version": 1, "initial": initial, "actions": actions,
            "comparison": "state_and_result" if rule_id == "inventory.reserve.idempotency" else "invariants",
            "reference": {name: programs()[name] for name in actions}, "examples": cases,
            "invariants": [{"id": "inventory-assertion", "rule": rule_id, "scope": scope, "phase": "post",
                            "guard": guard, "assertion": assertion}],
            "controls": [{"trace": control[0], "expected": control[1], "mutant": control[2],
                          "assertion": "inventory-assertion", "step": control[3]}],
            "min_generated": 2, "max_steps": steps,
        })
        spec_hash = write(spec_file, {
            "version": 2, "approval_revision": 1, "statement": CLAUSES[rule_id],
            "scope": "DMS Synthetic Pilot", "rules": {rule_id: {"1": {
                "fixture": fixture, "oracle": oracle, "oracle_sha256": oracle_hash}}},
        })
        rule = {"id": rule_id, "version": 1, "provenance": "USER_CONFIRMED", "approval": APPROVAL,
                "spec": spec_file, "spec_hash": spec_hash, "scope": "DMS Synthetic Pilot",
                "assumptions": [], "exceptions": []}
        rule["revision_hash"] = digest(rule)
        pins[rule_id] = digest({"rule_revision": rule["revision_hash"], "spec": spec_hash,
                                "oracle": oracle_hash, "fixture": fixture_hash})
        rules.append(rule)
        obligations.append({"id": rule_name, "rule": rule_id, "version": 1, "rule_revision": rule["revision_hash"],
                            "required": True, "applicable": True, "reason": "Approved synthetic pilot",
                            "capability": "pbt" if steps == 1 else "stateful", "fixture": fixture,
                            "oracle": oracle, "dependencies": [], "budget": {"seconds": 15}})
    write(output, {"schema_version": 2, "mode": "synthetic", "rules": rules, "obligations": obligations})
    return pins


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))
