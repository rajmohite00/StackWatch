"""Authentication enums."""

from __future__ import annotations

from enum import StrEnum


class EmailTokenPurpose(StrEnum):
    """Supported single-use email token purposes."""

    VERIFY_EMAIL = "verify_email"
    RESET_PASSWORD = "reset_password"  # noqa: S105
