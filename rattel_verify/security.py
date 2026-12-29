"""Secret masking and sensitive-file exclusion (harvested & upgraded from Rattel)."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re

MODES = frozenset({"LOCAL_PRIVATE", "SYNTHETIC_TEST", "AI_ASSISTED"})
_DATA_FILE_RE = re.compile(
    r"(?:^|/)(?:[.]env(?:[.]|/|$)|dumps?(?:/|[._-])|backups?(?:/|[._-])|"
    r"(?:customers?|employees?|patients?|production)(?:/|[._-]))|"
    r"[.](?:sqlite[0-9]*|db[0-9]*|bak|dump|sql|mdf|ldf|pfx|pem|key|csv|parquet)(?:[-.]|$)", re.I,
)
_DSN_RE = re.compile(r'''\b(?:postgres(?:ql)?|mariadb|mysql|mongodb(?:[+]srv)?|mssql|sqlserver)://[^\s"']+''', re.I)
_CANARY_RE = re.compile(r"\bCANARY_[A-Z0-9_]+\b", re.I)
PRIVATE_FIELDS = frozenset({"authorization", "set_cookie", "cookie", "token", "password", "credential",
                            "credentials", "dsn", "connection_string", "api_key", "raw_response", "raw_body"})

SENSITIVE_PATH_RE = re.compile(
    r"(?:secret|credentials|connection[._-]?strings?|database[._-]?url|db[._-]?config|service[._-]?account|firebase[._-]?config|private[._-]?key|\.env(?:\.|$)|\.min\.)",
    re.IGNORECASE,
)

_PRIVATE_KEY_RE = re.compile(
    r"-----BEGIN [^-]*PRIVATE KEY-----[\s\S]*?-----END [^-]*PRIVATE KEY-----"
)
_SK_KEY_RE = re.compile(r"\bsk-[\w-]{15,}\b")
_GOOGLE_KEY_RE = re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")
_GITHUB_PAT_RE = re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")
_BEARER_RE = re.compile(r"(\bBearer\s+)[A-Za-z0-9._~+/=-]{16,}", re.IGNORECASE)
_KV_SECRET_RE = re.compile(
    r"""((?:password|api[_-]?key|secret|access[_-]?token)["']?\s*[:=]\s*["'])[^"'\r\n]+""",
    re.IGNORECASE,
)


def is_sensitive_path(rel_path: str) -> bool:
    """Return True if a relative file path should be excluded from AI/export payloads."""
    name = rel_path.replace("\\", "/")
    return bool(SENSITIVE_PATH_RE.search(name) or _DATA_FILE_RE.search(name))


def privacy_mode(value=None):
    mode = value if value is not None else os.getenv("RATTEL_PRIVACY_MODE", "LOCAL_PRIVATE")
    if not isinstance(mode, str) or mode not in MODES:
        raise ValueError("PRIVACY_POLICY_INVALID")
    return mode


def linked(path):
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def workspace_file(root, relative):
    """Decline sensitive and linked paths before opening anything."""
    if not isinstance(relative, str) or len(relative) > 240:
        raise ValueError("UNSAFE_PATH")
    path = Path(relative)
    if not path.parts or path.anchor or any(
        part == ".." or ":" in part or part.endswith((".", " "))
        or (os.name == "nt" and getattr(os.path, "isreserved", lambda p: Path(p).is_reserved())(part))
        for part in path.parts
    ):
        raise ValueError("UNSAFE_PATH")
    if is_sensitive_path(relative):
        raise ValueError("EXCLUDED_SENSITIVE")
    current = Path(root)
    for part in path.parts:
        current /= part
        if linked(current):
            raise ValueError("LINKED_INPUT")
    if not current.is_file():
        raise ValueError("INPUT_NOT_REGULAR_FILE")
    return current


def approve_ai_context(value, *, mode=None):
    if privacy_mode(mode) != "AI_ASSISTED":
        raise ValueError("AI_CONTEXT_BLOCKED_BY_PRIVACY_MODE")
    if mask_secrets(value) != value:
        raise ValueError("CONTEXT_EXPANSION_DENIED")


def read_approved_ai_source(root, relative):
    """Require an operator-pinned workspace/files manifest before reading source."""
    if privacy_mode() != "AI_ASSISTED":
        raise ValueError("AI_CONTEXT_BLOCKED_BY_PRIVACY_MODE")
    text = os.getenv("RATTEL_AI_FILE_SCOPE", "")
    need_scope = "CONTEXT_EXPANSION_DENIED"
    if not text or len(text) > 16384:
        raise ValueError(need_scope)
    try:
        scope = json.loads(text)
        root = Path(root).resolve()
        fingerprint = hashlib.sha256(json.dumps(scope, sort_keys=True, separators=(",", ":"),
                                               allow_nan=False).encode()).hexdigest()
        if (set(scope) != {"root", "files"} or Path(scope["root"]) != root
                or fingerprint not in os.getenv("RATTEL_APPROVED_AI_CONTEXTS", "").split(",")
                or not isinstance(scope["files"], dict) or len(scope["files"]) > 64
                or relative not in scope["files"]):
            raise ValueError(need_scope)
        with workspace_file(root, relative).open("rb") as stream:
            data = stream.read(24001)
        if len(data) > 24000 or hashlib.sha256(data).hexdigest() != scope["files"][relative]:
            raise ValueError(need_scope)
        value = data.decode("utf-8-sig")
        approve_ai_context(value)
        return value
    except (KeyError, TypeError, OSError, RecursionError) as exc:
        raise ValueError(need_scope) from exc


def safe_replay_payload(value):
    try:
        raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        return len(raw) <= 16384 and value == minimize(value)
    except (ValueError, TypeError, RecursionError):
        return False


def minimize(value):
    """Last-line export protection. Structured adapters must project before this."""
    if isinstance(value, dict):
        return {mask_secrets(k): minimize(v) for k, v in value.items()
                if isinstance(k, str) and k.casefold().replace("-", "_") not in PRIVATE_FIELDS
                and not re.search(r"(?i)^(?:raw[ _-]?(?:request|response|body)|(?:access|refresh)[ _-]?token|stderr_raw|stdout_raw)$", k)}
    if isinstance(value, (list, tuple)):
        return [minimize(v) for v in value]
    return mask_secrets(value) if isinstance(value, str) else value



def mask_secrets(text: str) -> str:
    """Redact private keys, API keys, tokens, and inline secret assignments."""
    if not text:
        return text
    masked = _CANARY_RE.sub("[REDACTED]", _DSN_RE.sub("[REDACTED DSN]", text))
    masked = _PRIVATE_KEY_RE.sub("[PRIVATE KEY]", masked)
    masked = _SK_KEY_RE.sub("[KEY]", masked)
    masked = _GOOGLE_KEY_RE.sub("[GOOGLE_KEY]", masked)
    masked = _GITHUB_PAT_RE.sub("[GITHUB_TOKEN]", masked)
    masked = _BEARER_RE.sub(r"\1[BEARER_TOKEN]", masked)
    masked = _KV_SECRET_RE.sub(r"\1[REDACTED]", masked)
    return masked
