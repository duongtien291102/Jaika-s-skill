"""Engine adapter contract: discover, plan, execute, replay and finalize."""
from importlib.metadata import PackageNotFoundError, version
import sys

from . import runner
from .schema import BUSINESS, INTEGRATION


def package_version(name):
    try:
        return version(name)
    except PackageNotFoundError:
        return None


class FoundationAdapter:
    version = "foundation-adapter/3"

    def discover(self, root):
        # No stack detector, test runner, solver or project imports here.
        business = sys.platform == "win32" and package_version("hypothesis") is not None
        return {**dict.fromkeys(INTEGRATION, sys.platform == "win32"), "pbt": business, "stateful": business, "discovery": sys.platform == "win32",
                "ast": True, "contract": True, "smt": package_version("z3-solver") is not None,
                "unittest": sys.platform == "win32", "fuzz": sys.platform == "win32",
                "windows_job": sys.platform == "win32"}

    def plan(self, root, obligation, oracle, seed):
        return {"root": str(root), "capability": obligation["capability"], "fixture": obligation["fixture"],
                "target": oracle["target"], "requires": oracle["requires"], "ensures": oracle["ensures"],
                "seed": seed}

    def execute(self, plan, seconds, memory, cancelled, require_job):
        return runner.execute(plan, seconds, memory, cancelled, require_job or plan["capability"] in BUSINESS)

    def replay(self, plan, seconds, memory, cancelled):
        return self.execute(plan, seconds, memory, cancelled, True)

    def finalize(self, result):
        from ..security import mask_secrets
        scope = {}
        for field in ("function", "input_domain", "preconditions", "postconditions", "verified_properties",
                      "assumptions", "limitations", "solver_result", "detail", "counts"):
            if field in result.get("scope", {}):
                # Store JSON-compatible types and redact string values without mutating keys.
                scope[field] = clean(result["scope"][field], mask_secrets)
        witness = clean(result.get("witness"), mask_secrets)
        return scope, witness


def clean(value, mask, depth=0):
    if depth >= 4:
        return None
    if isinstance(value, str):
        return mask(value)[:360]
    if isinstance(value, dict):
        return {mask(str(k))[:100]: clean(v, mask, depth + 1) for k, v in list(value.items())[:16]}
    if isinstance(value, list):
        return [clean(v, mask, depth + 1) for v in value[:16]]
    return value if value is None or type(value) in (int, bool, float) else None
