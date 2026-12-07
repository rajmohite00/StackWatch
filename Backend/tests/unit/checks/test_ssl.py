"""Unit tests for SSL certificate parsing, threshold deduplication, and severity rules."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from app.modules.checks.ssl import (
    classify_ssl_expiry_severity,
    compute_days_remaining,
    determine_ssl_threshold_to_notify,
    parse_der_certificate,
)


def _generate_self_signed_der(
    *,
    common_name: str = "api.example.com",
    san_names: list[str] | None = None,
    valid_from: datetime,
    valid_until: datetime,
    serial: int = 123456789,
) -> bytes:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.COMMON_NAME, common_name),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "StackWatch Test CA"),
        ]
    )
    builder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(serial)
        .not_valid_before(valid_from)
        .not_valid_after(valid_until)
    )
    if san_names:
        builder = builder.add_extension(
            x509.SubjectAlternativeName([x509.DNSName(n) for n in san_names]),
            critical=False,
        )
    cert = builder.sign(key, hashes.SHA256())
    return cert.public_bytes(serialization.Encoding.DER)


def test_parse_der_certificate_valid_and_days_remaining() -> None:
    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    der = _generate_self_signed_der(
        common_name="app.example.com",
        san_names=["app.example.com", "www.example.com"],
        valid_from=now - timedelta(days=30),
        valid_until=now + timedelta(days=14, hours=2),
        serial=0xABCDEF,
    )
    parsed = parse_der_certificate(
        der,
        hostname="app.example.com",
        checked_at=now,
        is_valid=True,
        validation_error=None,
    )
    assert parsed.is_valid is True
    assert parsed.days_remaining == 14
    assert parsed.serial_number == "abcdef"
    assert parsed.san == ["app.example.com", "www.example.com"]
    assert parsed.issuer is not None and "StackWatch Test CA" in parsed.issuer
    assert parsed.subject is not None and "app.example.com" in parsed.subject


def test_parse_der_certificate_marks_expired_invalid() -> None:
    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    der = _generate_self_signed_der(
        valid_from=now - timedelta(days=90),
        valid_until=now - timedelta(days=2),
    )
    parsed = parse_der_certificate(
        der,
        hostname="expired.example.com",
        checked_at=now,
        is_valid=True,
        validation_error=None,
    )
    assert parsed.days_remaining == -2
    assert parsed.is_valid is False


def test_compute_days_remaining_whole_days() -> None:
    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    assert compute_days_remaining(now + timedelta(days=30, hours=12), now=now) == 30
    assert compute_days_remaining(now - timedelta(hours=1), now=now) == -1


def test_ssl_thresholds_once_per_serial_and_reset_on_renewal() -> None:
    # > 30 days: no alert
    assert (
        determine_ssl_threshold_to_notify(
            is_valid=True,
            days_remaining=45,
            serial_number="s1",
            previous_serial=None,
            previous_last_threshold=None,
        )
        is None
    )

    # First time <= 30 days -> notifies 30
    assert (
        determine_ssl_threshold_to_notify(
            is_valid=True,
            days_remaining=29,
            serial_number="s1",
            previous_serial=None,
            previous_last_threshold=None,
        )
        == 30
    )

    # Still in 30-day band (day 20) with same serial -> no duplicate alert
    assert (
        determine_ssl_threshold_to_notify(
            is_valid=True,
            days_remaining=20,
            serial_number="s1",
            previous_serial="s1",
            previous_last_threshold=30,
        )
        is None
    )

    # Crosses into 14, 7, 3, 1 thresholds once each
    assert (
        determine_ssl_threshold_to_notify(
            is_valid=True,
            days_remaining=14,
            serial_number="s1",
            previous_serial="s1",
            previous_last_threshold=30,
        )
        == 14
    )
    assert (
        determine_ssl_threshold_to_notify(
            is_valid=True,
            days_remaining=7,
            serial_number="s1",
            previous_serial="s1",
            previous_last_threshold=14,
        )
        == 7
    )
    assert (
        determine_ssl_threshold_to_notify(
            is_valid=True,
            days_remaining=3,
            serial_number="s1",
            previous_serial="s1",
            previous_last_threshold=7,
        )
        == 3
    )
    assert (
        determine_ssl_threshold_to_notify(
            is_valid=True,
            days_remaining=1,
            serial_number="s1",
            previous_serial="s1",
            previous_last_threshold=3,
        )
        == 1
    )
    assert (
        determine_ssl_threshold_to_notify(
            is_valid=True,
            days_remaining=0,
            serial_number="s1",
            previous_serial="s1",
            previous_last_threshold=1,
        )
        is None
    )

    # Renewed certificate with a new serial resets threshold state
    assert (
        determine_ssl_threshold_to_notify(
            is_valid=True,
            days_remaining=28,
            serial_number="s2",
            previous_serial="s1",
            previous_last_threshold=1,
        )
        == 30
    )

    # Invalid cert does not trigger expiry threshold alerts (handled as ssl_invalid)
    assert (
        determine_ssl_threshold_to_notify(
            is_valid=False,
            days_remaining=10,
            serial_number="s1",
            previous_serial=None,
            previous_last_threshold=None,
        )
        is None
    )


def test_classify_ssl_expiry_severity() -> None:
    assert classify_ssl_expiry_severity(30) == "minor"
    assert classify_ssl_expiry_severity(14) == "minor"
    assert classify_ssl_expiry_severity(7) == "major"
    assert classify_ssl_expiry_severity(4) == "major"
    assert classify_ssl_expiry_severity(3) == "critical"
    assert classify_ssl_expiry_severity(0) == "critical"


def test_ac_09_1_ssl_notification_suppressed_until_next_threshold() -> None:
    # Already notified at 14 days for this cert serial -> 13 days remaining stays silent
    assert (
        determine_ssl_threshold_to_notify(
            is_valid=True,
            days_remaining=13,
            serial_number="s-ac-09",
            previous_serial="s-ac-09",
            previous_last_threshold=14,
        )
        is None
    )
    # Reaching the 7-day bucket emits the next notification
    assert (
        determine_ssl_threshold_to_notify(
            is_valid=True,
            days_remaining=7,
            serial_number="s-ac-09",
            previous_serial="s-ac-09",
            previous_last_threshold=14,
        )
        == 7
    )
