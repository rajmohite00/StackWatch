"""Secret and PII redaction utilities for logs, snippets, and AI evidence."""

from __future__ import annotations

import fnmatch
import math
import re
from collections import Counter
from typing import Any
from urllib.parse import urlsplit, urlunsplit

SENSITIVE_KEY_RE = re.compile(
    r"(password|passwd|secret|token|authorization|cookie|api[_-]?key|private[_-]?key|session)",
    re.IGNORECASE,
)

_TOKEN_PATTERNS: tuple[re.Pattern[str], ...] = (
    # GitHub tokens
    re.compile(r"\b(?:ghp|gho|ghs|ghu)_[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    # StackWatch deploy tokens
    re.compile(r"\bswd_[A-Za-z0-9]{6,}_[A-Za-z0-9_-]{16,}\b"),
    # AWS access keys
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    # Stripe keys
    re.compile(r"\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}\b"),
    # Slack tokens
    re.compile(r"\bxox[abpr]-[A-Za-z0-9-]{10,}\b"),
    # OpenAI / Anthropic style keys
    re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_-]{20,}\b"),
    # JWTs
    re.compile(r"\beyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\b"),
)

_PRIVATE_KEY_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
    re.MULTILINE,
)

_KEY_VALUE_RE = re.compile(
    r"(?i)\b(password|passwd|secret|token|api[_-]?key|authorization|cookie|session)"
    r"(\s*[:=]\s*)(?:\"[^\"]*\"|'[^']*'|\S+)"
)

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")

_URL_CREDENTIALS_RE = re.compile(r"(https?://)([^/@\s]+)@", re.IGNORECASE)

_HIGH_ENTROPY_TOKEN_RE = re.compile(r"\b[A-Za-z0-9+/=_-]{32,}\b")

_LOCKFILE_BASENAMES = frozenset(
    {
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "poetry.lock",
        "uv.lock",
        "pipfile.lock",
        "gemfile.lock",
        "go.sum",
        "cargo.lock",
    }
)


def normalize_repo_path(path: str) -> str | None:
    """Normalize a repository-relative POSIX path or return None if unsafe."""
    if not path or "\x00" in path:
        return None
    cleaned = path.strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    if not cleaned or cleaned.startswith("/"):
        return None
    parts = [p for p in cleaned.split("/") if p]
    if not parts or any(p in (".", "..") for p in parts):
        return None
    return "/".join(parts)


def is_forbidden_repo_path(path: str) -> bool:
    """Return True if path matches workflows, lockfiles, or sensitive secret patterns."""
    normalized = normalize_repo_path(path)
    if normalized is None:
        return True
    lowered = normalized.lower()
    parts = lowered.split("/")
    basename = parts[-1]

    if lowered.startswith(".github/workflows/") or lowered.startswith(".github/actions/"):
        return True
    if basename in _LOCKFILE_BASENAMES:
        return True
    if basename == ".env" or basename.startswith(".env."):
        return True
    if fnmatch.fnmatch(basename, "*.pem") or fnmatch.fnmatch(basename, "*.key"):
        return True
    if fnmatch.fnmatch(basename, "*.p12") or basename.startswith("id_rsa"):
        return True
    if parts[0] == "secrets" or "secrets" in parts[:-1]:
        return True
    return "credentials" in basename or "credentials" in parts


def _shannon_entropy(value: str) -> float:
    if not value:
        return 0.0
    counts = Counter(value)
    length = len(value)
    return -sum((count / length) * math.log2(count / length) for count in counts.values())


def _mask_high_entropy(match: re.Match[str]) -> str:
    token = match.group(0)
    if token.startswith("REDACTED"):
        return token
    if _shannon_entropy(token) > 4.0:
        return "[REDACTED_HIGH_ENTROPY]"
    return token


def strip_url_secrets(url: str) -> str:
    """Remove userinfo and query strings from a URL before logging or AI evidence."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return "[INVALID_URL]"
    hostname = parts.hostname or ""
    if ":" in hostname and not hostname.startswith("["):
        hostname = f"[{hostname}]"
    netloc = f"{hostname}:{parts.port}" if parts.port else hostname
    return urlunsplit((parts.scheme, netloc, parts.path, "", ""))


def redact_text(text: str, *, redact_high_entropy: bool = False) -> str:
    """Redact known secrets, key=value pairs, URL credentials, and emails from text."""
    if not text:
        return text

    result = _PRIVATE_KEY_RE.sub("[REDACTED_PRIVATE_KEY]", text)
    for pattern in _TOKEN_PATTERNS:
        result = pattern.sub("[REDACTED]", result)

    result = _URL_CREDENTIALS_RE.sub(r"\1[REDACTED]@", result)
    result = _KEY_VALUE_RE.sub(r"\1\2[REDACTED]", result)
    result = _EMAIL_RE.sub("[EMAIL]", result)

    if redact_high_entropy:
        result = _HIGH_ENTROPY_TOKEN_RE.sub(_mask_high_entropy, result)

    return result


def redact_mapping(data: dict[str, Any]) -> dict[str, Any]:
    """Recursively redact sensitive keys and string values in a mapping."""
    sanitized: dict[str, Any] = {}
    for key, value in data.items():
        if SENSITIVE_KEY_RE.search(str(key)):
            sanitized[key] = "[REDACTED]"
        elif isinstance(value, dict):
            sanitized[key] = redact_mapping(value)
        elif isinstance(value, list):
            sanitized[key] = [
                redact_mapping(item)
                if isinstance(item, dict)
                else (redact_text(item) if isinstance(item, str) else item)
                for item in value
            ]
        elif isinstance(value, str):
            sanitized[key] = redact_text(value)
        else:
            sanitized[key] = value
    return sanitized
