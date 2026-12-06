"""Audit log schemas and request context DTO."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from app.modules.audit.enums import ActorType


@dataclass(frozen=True, slots=True)
class AuditRequestContext:
    """HTTP metadata captured for audit log entries."""

    ip_address: str | None = None
    user_agent: str | None = None
    request_id: str | None = None


class AuditActorUserRead(BaseModel):
    """Minimal user metadata attached to an audit actor."""

    id: UUID
    full_name: str
    email: str


class AuditActorRead(BaseModel):
    """Public representation of an audit actor."""

    type: ActorType
    user_id: UUID | None = None
    user: AuditActorUserRead | None = None


class AuditLogRead(BaseModel):
    """Audit log entry returned by the API."""

    id: int
    action: str
    actor: AuditActorRead
    target_type: str | None = None
    target_id: str | None = None
    ip_address: str | None = None
    metadata: dict[str, Any]
    created_at: datetime
