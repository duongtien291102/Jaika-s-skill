"""Data-only Alpha 2 boundary. No provider or test-code execution."""
import re
from typing import Literal, TypedDict


class StructuredTest(TypedDict):
    test_id: str
    obligation_id: str
    arguments: list[int | str | bool | None]
    expected: int | str | bool | None


class TestProposal(TypedDict):
    schema_version: Literal[1]
    proposal_id: str
    tests: list[StructuredTest]
    oracle_ref: str
    oracle_sha256: str
    provenance: Literal["AI_PROPOSED", "CODE_INFERRED", "SPEC_DERIVED", "USER_CONFIRMED"]
    approval: Literal["PENDING", "APPROVED", "REJECTED"]
    generation_metadata: dict[str, str]


def validate_draft(payload, action_domains):
    """Provider JSON is an unconfirmed proposal. Approval is forbidden on input."""
    from .business_spec import bounded_data, trace
    from .schema import canonical, need, record
    from ..security import mask_secrets

    record(payload, "rule_ideas invariant_ideas scenario_ideas traces unit_cases")
    text = canonical(payload).decode("utf-8")
    need(len(text) <= 16384 and mask_secrets(text) == text, "Unsafe or oversized proposal")
    need(not re.search(r"(?i)\b(?:sqlite3|ATTACH\s+DATABASE|SELECT\s+.+?\s+FROM)\b|[.]env\b", text),
         "CONTEXT_EXPANSION_DENIED")
    for key in ("rule_ideas", "invariant_ideas", "scenario_ideas"):
        items = payload[key]
        need(isinstance(items, list) and len(items) <= 8, "Invalid idea list")
        for item in items:
            need(isinstance(item, str) and 1 <= len(item.strip()) <= 240, "Invalid proposal text")
    traces, unit_cases = payload["traces"], payload["unit_cases"]
    need(isinstance(traces, list) and len(traces) <= 8 and isinstance(unit_cases, list) and len(unit_cases) <= 8,
         "Invalid proposal cases")
    need(bool(traces or unit_cases or any(payload[k] for k in ("rule_ideas", "invariant_ideas", "scenario_ideas"))),
         "Proposal is empty")
    for case in traces:
        trace(case, action_domains)
    for case in unit_cases:
        record(case, "module function args expected")
        need(isinstance(case["module"], str) and len(case["module"]) <= 100
             and all(part.isidentifier() for part in case["module"].split("."))
             and isinstance(case["function"], str) and case["function"].isidentifier()
             and isinstance(case["args"], list) and len(case["args"]) <= 10, "Invalid Unit Test target")
        for value in [*case["args"], case["expected"]]:
            bounded_data(value)
            need(value is None or type(value) in (int, bool, str), "Unit Test only supports scalar data")
    return payload
