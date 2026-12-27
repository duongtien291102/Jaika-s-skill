"""Secret masking and sensitive-file exclusion (harvested & upgraded from Rattel)."""

from __future__ import annotations

import re

SENSITIVE_PATH_RE = re.compile(
    r"(?:secret|credentials|service[._-]?account|firebase[._-]?config|private[._-]?key|\.env(?:\.|$)|\.min\.)",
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
    return bool(SENSITIVE_PATH_RE.search(rel_path.replace("\\", "/")))


def mask_secrets(text: str) -> str:
    """Redact private keys, API keys, tokens, and inline secret assignments."""
    if not text:
        return text
    masked = _PRIVATE_KEY_RE.sub("[PRIVATE KEY]", text)
    masked = _SK_KEY_RE.sub("[KEY]", masked)
    masked = _GOOGLE_KEY_RE.sub("[GOOGLE_KEY]", masked)
    masked = _GITHUB_PAT_RE.sub("[GITHUB_TOKEN]", masked)
    masked = _BEARER_RE.sub(r"\1[BEARER_TOKEN]", masked)
    masked = _KV_SECRET_RE.sub(r"\1[REDACTED]", masked)
    return masked
