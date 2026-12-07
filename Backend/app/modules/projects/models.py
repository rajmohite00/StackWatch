"""Project and ProjectDeployToken SQLAlchemy models."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.modules.projects.enums import DeploymentSourceMode


class Project(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Production application grouping monitors, repository, and deployments."""

    __tablename__ = "projects"

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    slug: Mapped[str] = mapped_column(String(48), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    production_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    environment: Mapped[str] = mapped_column(
        String(40), nullable=False, default="production", server_default=text("'production'")
    )
    repository_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("repositories.id", ondelete="SET NULL"), nullable=True
    )
    deployment_source: Mapped[DeploymentSourceMode] = mapped_column(
        Enum(
            DeploymentSourceMode,
            name="deployment_source_mode",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=DeploymentSourceMode.API_ONLY,
        server_default=text("'api_only'"),
    )
    deployment_branch: Mapped[str | None] = mapped_column(String(255), nullable=True)
    deployment_workflow_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ai_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    public_status_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    public_status_slug: Mapped[str | None] = mapped_column(String(64), nullable=True)
    public_status_title: Mapped[str | None] = mapped_column(String(120), nullable=True)
    public_status_description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    regression_thresholds: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)

    __table_args__ = (
        Index(
            "ux_projects_org_slug_active",
            "organization_id",
            "slug",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ux_projects_public_status_slug_active",
            "public_status_slug",
            unique=True,
            postgresql_where=text("deleted_at IS NULL AND public_status_slug IS NOT NULL"),
        ),
        Index("ix_projects_organization_id", "organization_id"),
        Index("ix_projects_repository_id", "repository_id"),
    )


class ProjectDeployToken(UUIDPrimaryKeyMixin, Base):
    """Scoped bearer token used by customer CI to ingest deployments."""

    __tablename__ = "project_deploy_tokens"

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    token_prefix: Mapped[str] = mapped_column(String(8), nullable=False, unique=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (Index("ix_project_deploy_tokens_project_id", "project_id"),)


class MaintenanceWindow(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Scheduled maintenance period excluded from uptime percentages and incident alerts."""

    __tablename__ = "maintenance_windows"

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    monitor_ids: Mapped[list[UUID] | None] = mapped_column(
        ARRAY(PG_UUID(as_uuid=True)).with_variant(String, "sqlite"), nullable=True
    )
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (
        CheckConstraint("ends_at > starts_at", name="ck_maintenance_windows_range"),
        Index("ix_maintenance_windows_project_time", "project_id", "starts_at", "ends_at"),
    )
