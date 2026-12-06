"""Unit tests for secret and PII redaction."""

from __future__ import annotations

import pytest

from app.core.redaction import redact_mapping, redact_text, strip_url_secrets


@pytest.mark.parametrize(
    "secret",
    [
        "ghp_abcdefghijklmnopqrstuvwxyz123456",
        "github_pat_11ABCDEFG_0123456789abcdef",
        "swd_ab12cd34_secretvalue1234567890",
        "AKIAIOSFODNN7EXAMPLE",
        "sk_live_51N9xYzAbCdEfGhIjKlMnOp",
        "xoxb-1234567890-1234567890-abcdef",
        "sk-proj-abcdefghijklmnopqrstuvwxyz12",
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.signature123456",
    ],
)
def test_redact_known_tokens(secret: str) -> None:
    redacted = redact_text(f"token={secret} raw {secret}")
    assert secret not in redacted
    assert "[REDACTED]" in redacted


def test_redact_private_key_email_and_url() -> None:
    text = (
        "-----BEGIN RSA PRIVATE KEY-----\nMIIEpAIBAAKCAQEA\n-----END RSA PRIVATE KEY-----\n"
        "Contact admin@example.com or https://user:pass@api.example.com/hook"
    )
    out = redact_text(text)
    assert "MIIEpAIBAAKCAQEA" not in out
    assert "[REDACTED_PRIVATE_KEY]" in out
    assert "admin@example.com" not in out
    assert "[EMAIL]" in out
    assert "user:pass" not in out


def test_redact_high_entropy_and_mapping() -> None:
    high_entropy = "aB3dE6gH9jK2mN5pQ8rS1tU4vW7xY0zA2bC4"
    out = redact_text(f"blob={high_entropy}", redact_high_entropy=True)
    assert high_entropy not in out

    mapped = redact_mapping(
        {
            "password": "123",
            "nested": {"api_key": "abc"},
            "items": ["email a@b.com", {"secret": "xyz"}, 42],
            "ok": "hello",
        }
    )
    assert mapped["password"] == "[REDACTED]"
    assert mapped["nested"]["api_key"] == "[REDACTED]"
    assert mapped["items"][0] == "email [EMAIL]"
    assert mapped["items"][1]["secret"] == "[REDACTED]"
    assert mapped["items"][2] == 42
    assert mapped["ok"] == "hello"

    assert redact_text("") == ""
    assert redact_text("normal_low_entropy_aaaaaaaaaaaaaaaaaaaaaa", redact_high_entropy=True)
    assert strip_url_secrets("https://u:p@example.com/a?token=1") == "https://example.com/a"
    assert strip_url_secrets("http://[invalid") == "[INVALID_URL]"
