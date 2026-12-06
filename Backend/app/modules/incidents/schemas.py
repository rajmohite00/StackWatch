"""Pydantic schemas for incidents and incident timeline events."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.modules.incidents.enums import (
    IncidentResolution,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
)


class DeploymentRefRead(BaseModel):
    """Suspected or linked deployment reference attached to an incident."""

    id: UUID
    external_id: str
    environment: str
    commit_sha: str | None = None
    commit_message: str | None = None
    commit_author: str | None = None
    finished_at: datetime | None = None


class LatestAnalysisRefRead(BaseModel):
    """Summary reference to the latest AI analysis for an incident."""

    id: UUID
    status: str


class IncidentRead(BaseModel):
    """Incident detail and list summary."""

    id: UUID
    organization_id: UUID
    project_id: UUID
    project_name: str | None = None
    monitor_id: UUID | None = None
    monitor_name: str | None = None
    deployment_id: UUID | None = None
    deployment: DeploymentRefRead | None = None
    type: IncidentType
    severity: IncidentSeverity
    status: IncidentStatus
    title: str
    summary: str | None = None
    dedup_key: str
    opened_at: datetime
    acknowledged_at: datetime | None = None
    acknowledged_by_user_id: UUID | None = None
    acknowledged_by_name: str | None = None
    resolved_at: datetime | None = None
    resolved_by_user_id: UUID | None = None
    resolved_by_name: str | None = None
    resolution: IncidentResolution | None = None
    latest_analysis: LatestAnalysisRefRead | None = None
    created_at: datetime
    updated_at: datetime


class IncidentUpdate(BaseModel):
    """Payload to transition incident status (acknowledge or resolve)."""

    status: IncidentStatus
    note: str | None = Field(default=None, max_length=2000)

    @field_validator("note")
    @classmethod
    def clean_note(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class IncidentEventRead(BaseModel):
    """Timeline event belonging to an incident."""

    id: int
    incident_id: UUID
    kind: str
    actor_user_id: UUID | None = None
    actor_name: str | None = None
    data: dict[str, Any]
    created_at: datetime


class IncidentNoteCreate(BaseModel):
    """Payload to append a human note to an incident timeline."""

    note: str = Field(min_length=1, max_length=2000)

    @field_validator("note")
    @classmethod
    def clean_note(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Note cannot be blank.")
        return cleaned
