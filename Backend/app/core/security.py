"""Password hashing, token generation/hashing, HMAC signing, and CSRF helpers."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from functools import lru_cache
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.core.config import get_settings
from app.core.errors import ValidationFailedError

# OWASP ASVS / 12-SECURITY §2 defaults: time_cost=3, memory_cost=64 MiB, parallelism=4
_PASSWORD_HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)

_COMMON_PASSWORDS_PATH = Path(__file__).with_name("common_passwords.txt")


@lru_cache(maxsize=1)
def _load_common_passwords() -> frozenset[str]:
    if not _COMMON_PASSWORDS_PATH.exists():
        return frozenset()
    lines = _COMMON_PASSWORDS_PATH.read_text(encoding="utf-8", errors="ignore").splitlines()
    return frozenset(line.strip().lower() for line in lines if line.strip())


def validate_password_policy(password: str, email: str | None = None) -> None:
    """Enforce password length (10-128), non-email, and common-password checks."""
    if len(password) < 10 or len(password) > 128:
        raise ValidationFailedError(
            message="Password must be between 10 and 128 characters.",
            details={
                "fields": [{"field": "password", "message": "Password must be 10-128 characters."}]
            },
        )
    if email and password.strip().lower() == email.strip().lower():
        raise ValidationFailedError(
            message="Password must not match your email address.",
            details={"fields": [{"field": "password", "message": "Choose a stronger password."}]},
        )
    if password.strip().lower() in _load_common_passwords():
        raise ValidationFailedError(
            message="Password is too common.",
            details={"fields": [{"field": "password", "message": "Password is too common."}]},
        )


def hash_password(password: str) -> str:
    """Hash a password with Argon2id."""
    return _PASSWORD_HASHER.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a password against an Argon2id hash."""
    try:
        return _PASSWORD_HASHER.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def needs_password_rehash(password_hash: str) -> bool:
    """Return True if the stored Argon2id hash parameters are outdated."""
    return _PASSWORD_HASHER.check_needs_rehash(password_hash)


def generate_token(num_bytes: int = 32) -> str:
    """Generate a URL-safe random opaque token."""
    return secrets.token_urlsafe(num_bytes)


def hash_token(raw_token: str) -> str:
    """Return the SHA-256 hex digest (64 chars) of a token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def constant_time_compare(a: str, b: str) -> bool:
    """Compare two strings in constant time."""
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def sign_value(payload: str) -> str:
    """Sign a string payload with SECRET_KEY using HMAC-SHA256."""
    secret = get_settings().secret_key.get_secret_value().encode("utf-8")
    sig = hmac.new(secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def verify_signed_value(signed: str) -> str | None:
    """Verify an HMAC-signed payload and return the original string or None."""
    if "." not in signed:
        return None
    payload, sig = signed.rsplit(".", 1)
    expected = sign_value(payload).rsplit(".", 1)[1]
    if not hmac.compare_digest(sig, expected):
        return None
    return payload


def verify_github_signature(
    raw_body: bytes,
    signature_header: str | None,
    secret: str,
    previous_secret: str = "",
) -> bool:
    """Verify GitHub's X-Hub-Signature-256 header against current or previous secret."""
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    provided = signature_header.removeprefix("sha256=")
    for candidate in (secret, previous_secret):
        if not candidate:
            continue
        expected = hmac.new(candidate.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        if hmac.compare_digest(provided, expected):
            return True
    return False
