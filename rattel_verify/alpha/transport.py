"""Shared v3 option parser for CLI and HTTP/SSE."""
def options(data):
    if not isinstance(data, dict) or set(data) - {"folder", "registry", "profile", "seed", "require_job", "replay", "privacy_mode"}:
        raise ValueError("Invalid Alpha 1 request")
    if not isinstance(data.get("registry"), str):
        raise ValueError("Expected registry path relative to folder")
    return {"profile": data.get("profile", "STANDARD"), "seed": data.get("seed", 42),
            "require_job": data.get("require_job", False), "replay": data.get("replay"), "requested_privacy": data.get("privacy_mode")}
