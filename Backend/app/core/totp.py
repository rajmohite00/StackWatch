"""RFC 6238 TOTP generation/verification and single-use recovery code helpers."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

TOTP_PERIOD_SECONDS = 30
TOTP_DIGITS = 6
RECOVERY_CODE_COUNT = 8
_RECOVERY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_totp_secret() -> str:
    """Generate a 160-bit cryptographically random Base32 TOTP secret (unpadded)."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def build_otpauth_uri(secret: str, email: str, issuer: str = "StackWatch") -> str:
    """Construct a standard otpauth://totp/ URI for authenticator apps."""
    label = quote(f"{issuer}:{email}", safe=":")
    qs_issuer = quote(issuer, safe="")
    return (
        f"otpauth://totp/{label}?secret={secret}&issuer={qs_issuer}"
        f"&algorithm=SHA1&digits={TOTP_DIGITS}&period={TOTP_PERIOD_SECONDS}"
    )


def compute_totp_code(
    secret: str,
    *,
    time_step: int | None = None,
    for_time: int | None = None,
) -> str:
    """Compute a 6-digit RFC 6238 HMAC-SHA1 TOTP code for a given time or 30s counter."""
    normalized = secret.strip().upper()
    padded = normalized + "=" * (-len(normalized) % 8)
    key = base64.b32decode(padded, casefold=True)

    step = (
        time_step
        if time_step is not None
        else int((for_time if for_time is not None else time.time()) // TOTP_PERIOD_SECONDS)
    )
    msg = struct.pack(">Q", step)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % (
        10**TOTP_DIGITS
    )
    return f"{code_int:0{TOTP_DIGITS}d}"


def verify_totp_code(
    secret: str,
    code: str,
    *,
    window: int = 1,
    now_ts: int | None = None,
) -> int | None:
    """Verify a 6-digit TOTP code within +/- window steps. Returns matching time_step or None."""
    cleaned = code.strip().replace(" ", "")
    if len(cleaned) != TOTP_DIGITS or not cleaned.isdigit():
        return None
    current_step = int((now_ts if now_ts is not None else time.time()) // TOTP_PERIOD_SECONDS)
    for offset in range(-window, window + 1):
        step = current_step + offset
        expected = compute_totp_code(secret, time_step=step)
        if hmac.compare_digest(expected, cleaned):
            return step
    return None


def generate_recovery_codes(count: int = RECOVERY_CODE_COUNT) -> list[str]:
    """Generate human-readable single-use recovery codes formatted XXXX-XXXX."""
    codes: list[str] = []
    for _ in range(count):
        left = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(4))
        right = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(4))
        codes.append(f"{left}-{right}")
    return codes


def normalize_recovery_code(raw: str) -> str:
    """Normalize user-submitted recovery code by stripping hyphens/spaces and uppercasing."""
    return raw.strip().replace("-", "").replace(" ", "").upper()
