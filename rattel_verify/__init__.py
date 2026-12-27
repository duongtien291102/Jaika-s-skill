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

from .history import list_reports, load_seen_findings, normalize_finding_id, save_report
from .project_runner import inspect_project, inventory_project
from .security import is_sensitive_path, mask_secrets

__all__ = [
    "ALLOWED_FORBIDS",
    "ContractViolationError",
    "StaticContractError",
    "check_contract_regression",
    "contract",
    "inspect_project",
    "inventory_project",
    "is_sensitive_path",
    "list_reports",
    "load_seen_findings",
    "mask_secrets",
    "normalize_finding_id",
    "save_report",
    "verify_file_contracts_ast",
    "verify_source_contracts_ast",
]
