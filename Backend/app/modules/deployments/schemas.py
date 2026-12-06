"""Pydantic schemas for deployments and CI ingest payloads."""

from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.modules.deployments.enums import DeploymentSource, DeploymentStatus

_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")


class DeploymentRead(BaseModel):
    """Deployment record returned by list, detail, and ingest endpoints."""

    id: UUID
    organization_id: UUID
    project_id: UUID
    project_name: str | None = None
    repository_id: UUID | None = None
    source: DeploymentSource
    external_id: str
    environment: str
    status: DeploymentStatus
    commit_sha: str | None = None
    commit_message: str | None = None
    commit_author: str | None = None
    ref: str | None = None
    html_url: str | None = None
    started_at: datetime
    finished_at: datetime | None = None
    verdict: str | None = None
    inferred: bool = False
    created_at: datetime


class DeploymentIngestRequest(BaseModel):
    """Payload accepted by POST /ingest/deployments."""

    external_id: str = Field(min_length=1, max_length=100)
    environment: str = Field(default="production", min_length=1, max_length=40)
    status: DeploymentStatus
    commit_sha: str | None = Field(default=None, min_length=7, max_length=40)
    commit_message: str | None = Field(default=None, max_length=1000)
    commit_author: str | None = Field(default=None, max_length=200)
    ref: str | None = Field(default=None, max_length=255)
    url: str | None = Field(default=None, max_length=500)
    started_at: datetime | None = None
    finished_at: datetime | None = None

    @field_validator("external_id", "environment")
    @classmethod
    def clean_required_str(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("commit_sha")
    @classmethod
    def validate_sha(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip().lower()
        if not cleaned:
            return None
        if not _SHA_RE.fullmatch(cleaned):
            raise ValueError("commit_sha must be a 7-40 character hexadecimal SHA.")
        return cleaned

    @field_validator("url")
    @classmethod
    def validate_url_scheme(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            return None
        parsed = urlsplit(cleaned)
        if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
            raise ValueError("url must be an http or https URL.")
        return cleaned

    @model_validator(mode="after")
    def validate_timestamps(self) -> DeploymentIngestRequest:
        if self.started_at and self.finished_at and self.finished_at < self.started_at:
            raise ValueError("finished_at cannot be earlier than started_at.")
        return self
