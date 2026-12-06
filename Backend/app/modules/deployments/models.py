"""Deployment SQLAlchemy model."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, Enum, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.modules.deployments.enums import DeploymentSource, DeploymentStatus


class Deployment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Tracked application release ingested from GitHub or customer CI."""

    __tablename__ = "deployments"

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    repository_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("repositories.id", ondelete="SET NULL"), nullable=True
    )
    source: Mapped[DeploymentSource] = mapped_column(
        Enum(
            DeploymentSource,
            name="deployment_source",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
    )
    external_id: Mapped[str] = mapped_column(String(100), nullable=False)
    environment: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[DeploymentStatus] = mapped_column(
        Enum(
            DeploymentStatus,
            name="deployment_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
    )
    commit_sha: Mapped[str | None] = mapped_column(String(40), nullable=True)
    commit_message: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    commit_author: Mapped[str | None] = mapped_column(String(200), nullable=True)
    ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    html_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    early_comparison_done_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    final_comparison_done_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "source",
            "external_id",
            name="uq_deployments_project_source_external",
        ),
        Index("ix_deployments_project_finished", "project_id", text("finished_at DESC")),
        Index("ix_deployments_commit_sha", "project_id", "commit_sha"),
        Index(
            "ix_deployments_comparison_due",
            "finished_at",
            postgresql_where=text("status = 'success' AND final_comparison_done_at IS NULL"),
        ),
    )
