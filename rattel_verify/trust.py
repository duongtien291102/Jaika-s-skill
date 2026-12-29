"""Local operator approval for running project code with host privileges."""
import os
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path


ISOLATION_REQUIRED = "PROJECT_OS_ISOLATION_UNAVAILABLE"
# The callable in examples/v03-alpha-dms/fixture/inventory.py was reviewed as a
# closed synthetic transition with no imports or host IO. Operator trust alone
# does not admit arbitrary project source.
OWNED_CALLABLE_SHA256 = "fd0e59eec0a0816245b8c3a48682750c55ffc62137a764dda738d91416857a01"


def reviewed_callable(checksum):
    return checksum == OWNED_CALLABLE_SHA256


_copy = ContextVar("reviewed_copy", default=None)


@contextmanager
def reviewed_copy(source, target):
    if not trusted_project(source):
        raise PermissionError("Project copy requires operator trust.")
    token = _copy.set((Path(source).resolve(), Path(target).resolve()))
    try:
        yield
    finally:
        _copy.reset(token)


def trusted_project(root):
    pair = _copy.get()
    if pair and Path(root).resolve() == pair[1]:
        root = pair[0]
    approved = os.environ.get("RATTEL_TRUSTED_PROJECT", "")
    return bool(approved and Path(approved).is_absolute() and Path(approved).resolve() == Path(root).resolve())


def require_trust(root):
    if not trusted_project(root):
        raise PermissionError("Project execution requires operator trust.")
    raise PermissionError(ISOLATION_REQUIRED)
