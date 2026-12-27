"""Rattle-inspired contract and Negative-Space static AST verification engine."""

from .contracts import (
    ALLOWED_FORBIDS,
    ContractViolationError,
    StaticContractError,
    check_contract_regression,
    contract,
    verify_file_contracts_ast,
    verify_source_contracts_ast,
)

__all__ = [
    "ALLOWED_FORBIDS",
    "ContractViolationError",
    "StaticContractError",
    "check_contract_regression",
    "contract",
    "verify_file_contracts_ast",
    "verify_source_contracts_ast",
]
