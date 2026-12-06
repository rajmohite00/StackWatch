"""Pydantic schemas for user accounts and sessions."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class UserRead(BaseModel):
    """Authenticated user representation."""

    id: UUID
    email: str
    full_name: str
    email_verified: bool
    totp_enabled: bool = False
    created_at: datetime


class UserUpdate(BaseModel):
    """Payload to update the current user's profile."""

    full_name: str = Field(min_length=1, max_length=120)


class PasswordChangeRequest(BaseModel):
    """Payload to change the current user's password."""

    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=10, max_length=128)


class AccountDeleteRequest(BaseModel):
    """Payload confirming account deletion."""

    password: str = Field(min_length=1, max_length=128)


class SessionRead(BaseModel):
    """Active user session metadata."""

    id: UUID
    ip_address: str | None
    user_agent: str | None
    created_at: datetime
    last_seen_at: datetime
    current: bool


class TotpStatusRead(BaseModel):
    """Current user's two-factor authentication status."""

    enabled: bool
    enabled_at: datetime | None = None
    remaining_recovery_codes: int = 0


class TotpSetupRequest(BaseModel):
    """Password confirmation required before initiating TOTP setup."""

    current_password: str = Field(min_length=1, max_length=128)


class TotpSetupResponse(BaseModel):
    """Base32 TOTP secret and otpauth URI generated during enrollment."""

    secret: str
    otpauth_uri: str


class TotpConfirmRequest(BaseModel):
    """6-digit authenticator verification code confirming TOTP enrollment."""

    code: str = Field(min_length=6, max_length=12)


class TotpConfirmResponse(BaseModel):
    """Result of enabling TOTP 2FA with one-time plaintext recovery codes."""

    enabled: bool
    recovery_codes: list[str]


class TotpRecoveryRegenerateRequest(BaseModel):
    """Password confirmation required to rotate all unused recovery codes."""

    current_password: str = Field(min_length=1, max_length=128)


class TotpRecoveryCodesResponse(BaseModel):
    """Newly issued single-use recovery codes (shown once)."""

    recovery_codes: list[str]


class TotpDisableRequest(BaseModel):
    """Password plus active TOTP or recovery code required to disable 2FA."""

    current_password: str = Field(min_length=1, max_length=128)
    code: str = Field(min_length=6, max_length=32)
