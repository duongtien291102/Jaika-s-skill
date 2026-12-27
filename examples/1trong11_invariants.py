"""Rattle-style @contract invariants modeled on real rules from D:\\1trong11.

Written directly with Gemini Helium inside Antigravity.
Verifies:
1. Static AST negative-space proof (no network, subprocess, filesystem_write, eval).
2. Runtime @contract preconditions (requires) and postconditions (ensures).
3. Randomized property-based check (500 cases) over valid & boundary inputs.
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from rattel_verify import ContractViolationError, contract

UINT32_MAX = 0xFFFFFFFF


@contract(
    requires=[
        (lambda balance, price: balance >= 0 and price > 0, "non_negative_balance_and_positive_price"),
        (lambda balance, price: price <= balance, "insufficient_balance"),
    ],
    ensures=[
        (lambda result: result >= 0, "balance_never_negative"),
        (lambda result, balance, price: result + price == balance, "conservation_of_funds"),
    ],
    forbids=("network", "subprocess", "filesystem_write", "eval"),
)
def spend_canteen(balance: int, price: int) -> int:
    """Deduct canteen purchase while guaranteeing balance never drops below 0."""
    return balance - price


@contract(
    requires=[
        (lambda current_month, last_resolved_month: current_month >= 1, "valid_month"),
        (lambda current_month, last_resolved_month: last_resolved_month < current_month, "no_duplicate_month_resolve"),
    ],
    ensures=[
        (lambda result, health: (health > 0) or (result == "ENDING"), "dead_player_must_end"),
        (lambda result: result in ("PLAYING", "ENDING"), "valid_status"),
    ],
    forbids=("network", "subprocess", "filesystem_write", "eval"),
)
def advance_month(current_month: int, last_resolved_month: int, health: int) -> str:
    """Model 1trong11 BUG-09 (health <= 0 -> ENDING) and BUG-14 (no double resolve)."""
    if health <= 0:
        return "ENDING"
    return "PLAYING"


@contract(
    requires=[
        (lambda legacy_rng: isinstance(legacy_rng, int) and not isinstance(legacy_rng, bool), "must_be_int"),
        (lambda legacy_rng: 0 <= legacy_rng <= UINT32_MAX, "must_fit_uint32"),
    ],
    ensures=[
        (lambda result, legacy_rng: result == legacy_rng, "exact_seed_preservation"),
        (lambda result: 0 <= result <= UINT32_MAX, "result_in_uint32_range"),
    ],
    forbids=("network", "subprocess", "filesystem_write", "eval"),
)
def migrate_rng_state(legacy_rng: int) -> int:
    """Preserve uint32 RNG seeds including 0 (never falsy fallback) and 4294967295."""
    return legacy_rng


def _run_property_checks(samples: int = 500) -> None:
    rng = random.Random(2026)

    # 1. Valid randomized inputs must satisfy all contracts.
    for _ in range(samples):
        balance = rng.randint(1, 1_000_000)
        price = rng.randint(1, balance)
        assert spend_canteen(balance, price) == balance - price

        month = rng.randint(1, 120)
        health = rng.randint(-20, 100)
        status = advance_month(month, month - 1, health)
        assert status == ("ENDING" if health <= 0 else "PLAYING")

        seed = rng.randint(0, UINT32_MAX)
        assert migrate_rng_state(seed) == seed

    # 2. Boundary seeds from 1trong11 must be preserved exactly.
    assert migrate_rng_state(0) == 0
    assert migrate_rng_state(UINT32_MAX) == UINT32_MAX

    # 3. Forbidden inputs must be rejected by @contract requires.
    for label, fn in (
        ("overdraft_spend", lambda: spend_canteen(500, 700)),
        ("duplicate_month_BUG14", lambda: advance_month(5, 5, 80)),
        ("rng_overflow", lambda: migrate_rng_state(UINT32_MAX + 1)),
    ):
        try:
            fn()
        except ContractViolationError as exc:
            print(f"PASS reject [{label}]: {exc}")
        else:
            raise AssertionError(f"Expected ContractViolationError for {label}")

    print(f"PASS property checks: {samples * 3} randomized cases + 2 boundary seeds + 3 violation rejections.")


if __name__ == "__main__":
    _run_property_checks()
