"""TLS certificate inspection, days-remaining computation, and threshold classification."""

from __future__ import annotations

import socket
import ssl
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlsplit

import certifi
from cryptography import x509
from cryptography.x509.oid import ExtensionOID

from app.core.errors import BlockedTargetError, ValidationFailedError
from app.core.netguard import resolve_and_check
from app.core.time import utcnow

SSL_WARNING_THRESHOLDS: tuple[int, ...] = (30, 14, 7, 3, 1)


@dataclass(frozen=True, slots=True)
class SslInspectionResult:
    """Normalized TLS certificate inspection outcome."""

    hostname: str
    checked_at: datetime
    is_valid: bool
    validation_error: str | None
    issuer: str | None
    subject: str | None
    san: list[str] | None
    serial_number: str | None
    not_before: datetime | None
    not_after: datetime | None
    days_remaining: int | None


def compute_days_remaining(not_after: datetime, *, now: datetime) -> int:
    """Compute whole days remaining until certificate expiration."""
    return int((not_after - now).total_seconds() // 86400)


def determine_ssl_threshold_to_notify(
    *,
    is_valid: bool,
    days_remaining: int | None,
    serial_number: str | None,
    previous_serial: str | None,
    previous_last_threshold: int | None,
) -> int | None:
    """Return the threshold day (30/14/7/3/1) to alert on once per serial, or None."""
    if not is_valid or days_remaining is None or days_remaining < 0:
        return None

    matching = [t for t in SSL_WARNING_THRESHOLDS if days_remaining <= t]
    if not matching:
        return None

    bucket = min(matching)
    if previous_serial is None or serial_number != previous_serial:
        return bucket
    if previous_last_threshold is None or bucket < previous_last_threshold:
        return bucket
    return None


def classify_ssl_expiry_severity(days_remaining: int) -> str:
    """Return incident severity string ('critical'|'major'|'minor') for expiring valid cert."""
    if days_remaining <= 3:
        return "critical"
    if days_remaining <= 7:
        return "major"
    return "minor"


def parse_der_certificate(
    der_bytes: bytes,
    *,
    hostname: str,
    checked_at: datetime,
    is_valid: bool,
    validation_error: str | None,
) -> SslInspectionResult:
    """Parse DER-encoded X.509 certificate metadata."""
    cert = x509.load_der_x509_certificate(der_bytes)
    issuer = cert.issuer.rfc4514_string()[:300] or None
    subject = cert.subject.rfc4514_string()[:300] or None
    serial_hex = format(cert.serial_number, "x")[:100]

    san_list: list[str] = []
    try:
        san_ext = cert.extensions.get_extension_for_oid(ExtensionOID.SUBJECT_ALTERNATIVE_NAME)
        if isinstance(san_ext.value, x509.SubjectAlternativeName):
            for name in san_ext.value:
                san_list.append(str(name.value))
    except x509.ExtensionNotFound:
        san_list = []

    not_before = cert.not_valid_before_utc
    not_after = cert.not_valid_after_utc
    days_remaining = compute_days_remaining(not_after, now=checked_at)
    effective_valid = is_valid and days_remaining >= 0 and not_before <= checked_at

    return SslInspectionResult(
        hostname=hostname,
        checked_at=checked_at,
        is_valid=effective_valid,
        validation_error=validation_error,
        issuer=issuer,
        subject=subject,
        san=san_list or None,
        serial_number=serial_hex,
        not_before=not_before,
        not_after=not_after,
        days_remaining=days_remaining,
    )


def _fetch_peer_cert_der(
    *,
    pinned_ip: str,
    port: int,
    sni_hostname: str,
    verify: bool,
    timeout_s: float,
) -> bytes:
    if verify:
        ctx = ssl.create_default_context(cafile=certifi.where())
        ctx.check_hostname = True
    else:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE  # noqa: S501 - Fallback read only after verified failure

    with (
        socket.create_connection((pinned_ip, port), timeout=timeout_s) as raw_sock,
        ctx.wrap_socket(raw_sock, server_hostname=sni_hostname) as tls_sock,
    ):
        der = tls_sock.getpeercert(binary_form=True)
        if not der:
            raise ssl.SSLError("Server presented an empty certificate.")
        return der


def inspect_tls_certificate(
    url: str,
    *,
    allow_private: bool = False,
    timeout_s: float = 10.0,
) -> SslInspectionResult:
    """Connect to the monitor's HTTPS target using SSRF IP pinning and inspect its certificate."""
    now = utcnow()
    parsed = urlsplit(url.strip())
    fallback_host = (parsed.hostname or "unknown")[:253]

    try:
        resolved = resolve_and_check(
            url,
            allow_private=allow_private,
            dns_timeout_s=min(3.0, timeout_s),
        )
    except (BlockedTargetError, ValidationFailedError) as exc:
        return SslInspectionResult(
            hostname=fallback_host,
            checked_at=now,
            is_valid=False,
            validation_error=str(exc.message)[:300],
            issuer=None,
            subject=None,
            san=None,
            serial_number=None,
            not_before=None,
            not_after=None,
            days_remaining=None,
        )

    hostname = resolved.validated.ascii_host[:253]
    port = resolved.validated.port

    try:
        der_bytes = _fetch_peer_cert_der(
            pinned_ip=resolved.pinned_ip,
            port=port,
            sni_hostname=resolved.validated.ascii_host,
            verify=True,
            timeout_s=timeout_s,
        )
        return parse_der_certificate(
            der_bytes,
            hostname=hostname,
            checked_at=now,
            is_valid=True,
            validation_error=None,
        )
    except ssl.SSLError as verify_exc:
        validation_err = str(verify_exc)[:300]
        try:
            der_bytes = _fetch_peer_cert_der(
                pinned_ip=resolved.pinned_ip,
                port=port,
                sni_hostname=resolved.validated.ascii_host,
                verify=False,
                timeout_s=timeout_s,
            )
            return parse_der_certificate(
                der_bytes,
                hostname=hostname,
                checked_at=now,
                is_valid=False,
                validation_error=validation_err,
            )
        except (OSError, ssl.SSLError, ValueError):
            return SslInspectionResult(
                hostname=hostname,
                checked_at=now,
                is_valid=False,
                validation_error=validation_err,
                issuer=None,
                subject=None,
                san=None,
                serial_number=None,
                not_before=None,
                not_after=None,
                days_remaining=None,
            )
    except OSError as exc:
        return SslInspectionResult(
            hostname=hostname,
            checked_at=now,
            is_valid=False,
            validation_error=f"TLS connection failed: {exc}"[:300],
            issuer=None,
            subject=None,
            san=None,
            serial_number=None,
            not_before=None,
            not_after=None,
            days_remaining=None,
        )
