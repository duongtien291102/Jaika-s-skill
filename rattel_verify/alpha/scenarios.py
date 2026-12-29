"""Data-only business scenario templates. Assertions remain in the reviewed STS."""
from .schema import canonical, need, record

SCENARIOS = {
    "duplicate-request": 2,
    "retry": 2,
    "state-conflict": 2,
    "stale-data": 2,
    "calculation-rounding": 1,
    "time-boundary": 2,
    "invalid-workflow": 1,
    "batch": 1,
}


def expand(scenarios, actions, limit):
    from .business_spec import trace

    need(isinstance(scenarios, list) and len(scenarios) <= 8, "Too many business scenarios")
    cases = []
    for item in scenarios:
        record(item, "kind trace")
        kind = item["kind"]
        need(isinstance(kind, str) and kind in SCENARIOS, "Unknown business scenario")
        case = trace(item["trace"], actions)
        need(SCENARIOS[kind] <= len(case) <= limit, "Scenario step count outside policy")
        if kind == "duplicate-request":
            need(canonical(case[-1]) == canonical(case[-2]), "Duplicate request must repeat the action")
        cases.append(case)
    return cases
