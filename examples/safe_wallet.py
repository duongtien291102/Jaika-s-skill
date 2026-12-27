"""Example pure financial ledger module verified by Rattle-style contracts."""

from rattel_verify import contract


@contract(
    requires=[lambda balance, amount: balance >= 0 and amount > 0],
    ensures=[lambda result, balance, amount: result == balance + amount],
    forbids=("network", "subprocess", "filesystem_write", "eval"),
)
def deposit(balance: int, amount: int) -> int:
    """Deposit a positive integer amount into a non-negative balance."""
    return balance + amount


@contract(
    requires=[
        lambda sender, receiver, amount: sender >= 0 and receiver >= 0 and amount > 0,
        (lambda sender, amount: sender >= amount, "insufficient_balance"),
    ],
    ensures=[
        lambda result: result[0] >= 0 and result[1] >= 0,
        (lambda result, sender, receiver: result[0] + result[1] == sender + receiver, "conservation_of_funds"),
    ],
    forbids=("network", "subprocess", "filesystem_write", "eval"),
)
def transfer(sender: int, receiver: int, amount: int) -> tuple[int, int]:
    """Transfer funds while mathematically conserving total balance."""
    return sender - amount, receiver + amount


@contract(
    requires=[lambda amount, fee_bps: amount >= 0 and 0 <= fee_bps <= 1000],
    ensures=[lambda result, amount: 0 <= result <= amount],
    forbids=("network", "subprocess", "filesystem_write", "eval"),
)
def apply_tiered_fee(amount: int, fee_bps: int) -> int:
    """Deduct a basis-point fee (max 10%) without returning a negative amount."""
    fee = (amount * fee_bps) // 10000
    return amount - fee
