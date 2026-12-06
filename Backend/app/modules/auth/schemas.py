"""Pydantic schemas for authentication endpoints."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.modules.organizations.schemas import OrgWithRoleRead
from app.modules.users.schemas import UserRead


class SignupRequest(BaseModel):
    """Payload to register a new user account."""

    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(min_length=1, max_length=120)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@", 1)[1]:
            raise ValueError("Invalid email address.")
        return cleaned


class LoginRequest(BaseModel):
    """Email/password login payload."""

    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        return v.strip().lower()


class VerifyEmailRequest(BaseModel):
    """Token payload for email verification."""

    token: str = Field(min_length=10, max_length=256)


class ForgotPasswordRequest(BaseModel):
    """Email payload to request a password reset link."""

    email: str = Field(min_length=3, max_length=320)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        return v.strip().lower()


class ResetPasswordRequest(BaseModel):
    """Token and new password payload for resetting password."""

    token: str = Field(min_length=10, max_length=256)
    new_password: str = Field(min_length=10, max_length=128)


class AuthMeRead(BaseModel):
    """Authenticated user plus all organizations they belong to."""

    user: UserRead
    organizations: list[OrgWithRoleRead]


class LoginResponse(BaseModel):
    """Login result: full user data when authenticated or a 2FA challenge."""

    requires_2fa: bool = False
    challenge_token: str | None = None
    id: UUID | None = None
    email: str | None = None
    full_name: str | None = None
    email_verified: bool | None = None
    totp_enabled: bool = False
    created_at: datetime | None = None


class TwoFactorVerifyRequest(BaseModel):
    """Payload to complete login using a TOTP code or single-use recovery code."""

    challenge_token: str = Field(min_length=16, max_length=512)
    code: str = Field(min_length=6, max_length=32)
