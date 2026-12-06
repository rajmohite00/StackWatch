"""AiAnalysis and AiFeedback SQLAlchemy models."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.modules.ai.enums import AnalysisTrigger, FeedbackRating, JobStatus


class AiAnalysis(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Evidence-backed AI root cause analysis run for an incident."""

    __tablename__ = "ai_analyses"

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    incident_id: Mapped[UUID] = mapped_column(
        ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, name="job_status", values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        default=JobStatus.QUEUED,
    )
    trigger: Mapped[AnalysisTrigger] = mapped_column(
        Enum(
            AnalysisTrigger,
            name="analysis_trigger",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
    )
    requested_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    used_source_code: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    provider: Mapped[str | None] = mapped_column(String(40), nullable=True)
    model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    prompt_version: Mapped[str] = mapped_column(String(20), nullable=False)
    evidence: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSONB().with_variant(String, "sqlite"),
        nullable=True,
    )
    result: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB().with_variant(String, "sqlite"),
        nullable=True,
    )
    validation_warnings: Mapped[list[str]] = mapped_column(
        JSONB().with_variant(String, "sqlite"),
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    error_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_ai_analyses_incident", "incident_id", text("created_at DESC")),
        Index("ix_ai_analyses_org_created", "organization_id", "created_at"),
    )


class AiFeedback(UUIDPrimaryKeyMixin, Base):
    """Per-user helpful/not_helpful feedback on a completed AI analysis."""

    __tablename__ = "ai_feedback"

    analysis_id: Mapped[UUID] = mapped_column(
        ForeignKey("ai_analyses.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    rating: Mapped[FeedbackRating] = mapped_column(
        Enum(
            FeedbackRating,
            name="feedback_rating",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
    )
    comment: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("analysis_id", "user_id", name="uq_ai_feedback_analysis_user"),
    )
