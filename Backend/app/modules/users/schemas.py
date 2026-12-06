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
