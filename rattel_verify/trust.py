"""Local operator approval for running project code with host privileges."""
import os
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path


_copy = ContextVar("reviewed_copy", default=None)


@contextmanager
def reviewed_copy(source, target):
    require_trust(source)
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
        raise PermissionError("Project execution requires an exact absolute RATTEL_TRUSTED_PROJECT set by the operator.")
