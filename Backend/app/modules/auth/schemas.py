"""Pydantic schemas for authentication endpoints."""

from __future__ import annotations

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
