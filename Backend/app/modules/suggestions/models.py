"""CodeSuggestion SQLAlchemy model."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    CHAR,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.modules.ai.enums import Confidence
from app.modules.suggestions.enums import (
    PrChecksStatus,
    PullRequestStatus,
    RiskLevel,
    SuggestionStatus,
    VerificationStatus,
)


class CodeSuggestion(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Validated file diff suggestion generated from an AI root cause hypothesis."""

    __tablename__ = "code_suggestions"

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    analysis_id: Mapped[UUID] = mapped_column(
        ForeignKey("ai_analyses.id", ondelete="CASCADE"), nullable=False
    )
    incident_id: Mapped[UUID] = mapped_column(
        ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False
    )
    repository_id: Mapped[UUID] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False
    )
    hypothesis_index: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    status: Mapped[SuggestionStatus] = mapped_column(
        Enum(
            SuggestionStatus,
            name="suggestion_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=SuggestionStatus.GENERATING,
    )
    base_sha: Mapped[str] = mapped_column(CHAR(40), nullable=False)
    files: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSONB().with_variant(String, "sqlite"),
        nullable=True,
    )
    unified_diff: Mapped[str | None] = mapped_column(Text, nullable=True)
    diff_sha256: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    risk: Mapped[RiskLevel | None] = mapped_column(
        Enum(
            RiskLevel,
            name="risk_level",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
    )
    confidence: Mapped[Confidence | None] = mapped_column(
        Enum(
            Confidence,
            name="confidence_level",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
    )
    test_suggestions: Mapped[list[str]] = mapped_column(
        JSONB().with_variant(String, "sqlite"),
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    failure_reason: Mapped[str | None] = mapped_column(String(60), nullable=True)
    requested_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    rejected_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (Index("ix_code_suggestions_incident", "incident_id"),)


class PullRequestProposal(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Human-approved draft PR proposal and post-merge live fix verification state."""

    __tablename__ = "pull_request_proposals"

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    code_suggestion_id: Mapped[UUID] = mapped_column(
        ForeignKey("code_suggestions.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    approved_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    approved_diff_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    branch_name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[PullRequestStatus] = mapped_column(
        Enum(
            PullRequestStatus,
            name="pr_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=PullRequestStatus.CREATING,
    )
    github_pr_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    github_pr_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    head_sha: Mapped[str | None] = mapped_column(CHAR(40), nullable=True)
    checks_status: Mapped[PrChecksStatus] = mapped_column(
        Enum(
            PrChecksStatus,
            name="pr_checks_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=PrChecksStatus.NONE,
        server_default=text("'none'"),
    )
    merge_commit_sha: Mapped[str | None] = mapped_column(CHAR(40), nullable=True)
    verification_status: Mapped[VerificationStatus] = mapped_column(
        Enum(
            VerificationStatus,
            name="verification_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=VerificationStatus.NOT_STARTED,
        server_default=text("'not_started'"),
    )
    verification_deployment_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("deployments.id", ondelete="SET NULL"), nullable=True
    )
    verification_window_ends_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    verification_details: Mapped[dict[str, Any]] = mapped_column(
        JSONB().with_variant(String, "sqlite"),
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    error_code: Mapped[str | None] = mapped_column(String(60), nullable=True)

    __table_args__ = (
        Index("ix_pr_proposals_repo_number", "github_pr_number"),
        Index("ix_pr_proposals_head_sha", "head_sha"),
    )
