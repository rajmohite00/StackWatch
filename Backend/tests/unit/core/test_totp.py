"""Unit tests for RFC 6238 TOTP and single-use recovery code utilities."""

from __future__ import annotations

from app.core.totp import (
    TOTP_PERIOD_SECONDS,
    build_otpauth_uri,
    compute_totp_code,
    generate_recovery_codes,
    generate_totp_secret,
    normalize_recovery_code,
    verify_totp_code,
)


def test_totp_secret_uri_and_rfc6238_vector() -> None:
    secret = generate_totp_secret()
    assert len(secret) == 32
    assert "=" not in secret

    uri = build_otpauth_uri(secret, "sam@example.com")
    assert uri.startswith("otpauth://totp/StackWatch:sam%40example.com?")
    assert f"secret={secret}" in uri
    assert "digits=6&period=30" in uri

    # Verify RFC 6238 SHA-1 test secret ("12345678901234567890" -> GEZDGNBVGY3TQOJQ...)
    rfc_secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert compute_totp_code(rfc_secret, for_time=59) == "287082"

    now_ts = 1_700_000_015
    code_prev = compute_totp_code(secret, for_time=now_ts - TOTP_PERIOD_SECONDS)
    code_curr = compute_totp_code(secret, for_time=now_ts)
    code_next = compute_totp_code(secret, for_time=now_ts + TOTP_PERIOD_SECONDS)
    code_far = compute_totp_code(secret, for_time=now_ts + 2 * TOTP_PERIOD_SECONDS)

    assert verify_totp_code(secret, code_prev, window=1, now_ts=now_ts) is not None
    assert verify_totp_code(secret, code_curr, window=1, now_ts=now_ts) == now_ts // 30
    assert verify_totp_code(secret, code_next, window=1, now_ts=now_ts) is not None
    assert verify_totp_code(secret, code_far, window=1, now_ts=now_ts) is None
    assert verify_totp_code(secret, "abc123", window=1, now_ts=now_ts) is None


def test_recovery_codes_format_and_normalization() -> None:
    codes = generate_recovery_codes()
    assert len(codes) == 8
    assert len(set(codes)) == 8
    for code in codes:
        assert len(code) == 9
        assert code[4] == "-"
        assert normalize_recovery_code(f" {code.lower()} ") == code.replace("-", "")
