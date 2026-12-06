"""Unit tests for password hashing, policies, tokens, and HMAC verification."""

from __future__ import annotations

import hashlib
import hmac

import pytest

from app.core.errors import ValidationFailedError
from app.core.security import (
    constant_time_compare,
    generate_token,
    hash_password,
    hash_token,
    sign_value,
    validate_password_policy,
    verify_github_signature,
    verify_password,
    verify_signed_value,
)


def test_password_hashing_and_verification() -> None:
    pw = "CorrectHorseBatteryStaple99!"
    hashed = hash_password(pw)
    assert hashed.startswith("$argon2id$")
    assert verify_password(pw, hashed)
    assert not verify_password("wrong-password", hashed)


def test_password_policy_rejects_weak_inputs() -> None:
    with pytest.raises(ValidationFailedError):
        validate_password_policy("short")
    with pytest.raises(ValidationFailedError):
        validate_password_policy("user@example.com", email="user@example.com")
    with pytest.raises(ValidationFailedError):
        validate_password_policy("password123")
    validate_password_policy("UniqueStrongPassphrase#2026")


def test_tokens_and_signed_values() -> None:
    tok = generate_token()
    assert len(tok) >= 32
    assert len(hash_token(tok)) == 64
    assert constant_time_compare("abc", "abc")
    assert not constant_time_compare("abc", "abd")

    signed = sign_value("org:123")
    assert verify_signed_value(signed) == "org:123"
    assert verify_signed_value(signed + "tamper") is None


def test_github_webhook_signature_verification() -> None:
    body = b'{"action":"created"}'
    secret = "webhook-secret-1"
    prev = "webhook-secret-0"
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    prev_sig = "sha256=" + hmac.new(prev.encode(), body, hashlib.sha256).hexdigest()

    assert verify_github_signature(body, sig, secret)
    assert verify_github_signature(body, prev_sig, secret, prev)
    assert not verify_github_signature(body, None, secret)
    assert not verify_github_signature(body, "sha256=deadbeef", secret)
