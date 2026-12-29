"""An SMT witness remains symbolic until a supported replay boundary exists."""

def replay(source, node, finding, *, trusted=False, timeout_s=3):
    from .trust import ISOLATION_REQUIRED
    return {"status": "REPLAY_UNAVAILABLE", "reason": ISOLATION_REQUIRED}
