"""Symmetric field encryption helpers using MultiFernet for key rotation."""

from __future__ import annotations

import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.core.config import get_settings


def _get_multi_fernet() -> MultiFernet:
    raw_keys = get_settings().encryption_keys.get_secret_value().strip()
    if not raw_keys:
        raise RuntimeError("ENCRYPTION_KEYS is not configured.")
    keys = [Fernet(k.strip().encode("utf-8")) for k in raw_keys.split(",") if k.strip()]
    if not keys:
        raise RuntimeError("ENCRYPTION_KEYS contains no valid keys.")
    return MultiFernet(keys)


def encrypt_str(plaintext: str) -> bytes:
    """Encrypt a UTF-8 string into a Fernet token."""
    return _get_multi_fernet().encrypt(plaintext.encode("utf-8"))


def decrypt_str(token: bytes) -> str:
    """Decrypt a Fernet token back into a UTF-8 string."""
    try:
        return _get_multi_fernet().decrypt(token).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt protected field.") from exc


def encrypt_json(payload: Any) -> bytes:
    """Serialize JSON and encrypt it."""
    return encrypt_str(json.dumps(payload, separators=(",", ":")))


def decrypt_json(token: bytes) -> Any:
    """Decrypt a Fernet token and parse its JSON content."""
    return json.loads(decrypt_str(token))


def rotate_token(token: bytes) -> bytes:
    """Re-encrypt an existing Fernet token under the primary (first) key."""
    return _get_multi_fernet().rotate(token)
