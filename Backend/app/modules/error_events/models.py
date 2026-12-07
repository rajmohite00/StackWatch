"""ErrorEvent SQLAlchemy model storing redacted application exceptions and stack traces."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, UUIDPrimaryKeyMixin


class ErrorEvent(UUIDPrimaryKeyMixin, Base):
    """Sanitized application exception and stack-trace event scoped to a project."""

    __tablename__ = "error_events"

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    environment: Mapped[str] = mapped_column(
        String(40), nullable=False, default="production", server_default=text("'production'")
    )
    release_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    exception_type: Mapped[str] = mapped_column(String(120), nullable=False)
    message: Mapped[str] = mapped_column(String(1000), nullable=False)
    stacktrace: Mapped[str | None] = mapped_column(Text, nullable=True)
    frames: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB().with_variant(String, "sqlite"),
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    tags: Mapped[dict[str, Any]] = mapped_column(
        JSONB().with_variant(String, "sqlite"),
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    request_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("ix_error_events_project_occurred", "project_id", text("occurred_at DESC")),
        Index("ix_error_events_org_created", "organization_id", text("created_at DESC")),
    )
