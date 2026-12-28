"""Data-only Alpha 2 boundary. No provider or test-code execution."""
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
