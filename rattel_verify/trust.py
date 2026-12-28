"""Local operator approval for running project code with host privileges."""
import os
from pathlib import Path


def trusted_project(root):
    approved = os.environ.get("RATTEL_TRUSTED_PROJECT", "")
    return bool(approved and Path(approved).is_absolute() and Path(approved).resolve() == Path(root).resolve())


def require_trust(root):
    if not trusted_project(root):
        raise PermissionError("Project execution requires an exact absolute RATTEL_TRUSTED_PROJECT set by the operator.")
