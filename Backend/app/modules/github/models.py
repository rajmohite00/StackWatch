"""GithubInstallation, Repository, and GithubWebhookDelivery SQLAlchemy models."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.modules.github.enums import CodeAccessScope, GithubAppKind, WebhookDeliveryStatus


class GithubInstallation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Linked GitHub App installation owned by an organization."""

    __tablename__ = "github_installations"

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    app_kind: Mapped[GithubAppKind] = mapped_column(
        Enum(GithubAppKind, name="github_app_kind", values_callable=lambda e: [m.value for m in e]),
        nullable=False,
    )
    github_installation_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    account_login: Mapped[str] = mapped_column(String(100), nullable=False)
    account_type: Mapped[str] = mapped_column(String(20), nullable=False)
    account_github_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    repository_selection: Mapped[str] = mapped_column(String(10), nullable=False)
    permissions: Mapped[dict[str, Any]] = mapped_column(
        JSONB().with_variant(String, "sqlite"),
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    suspended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    installed_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "app_kind",
            "github_installation_id",
            name="uq_github_installations_app_install",
        ),
        Index("ix_github_installations_org", "organization_id"),
    )


class Repository(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """GitHub repository synchronized under an organization's installation(s)."""

    __tablename__ = "repositories"

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    github_repo_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    default_branch: Mapped[str] = mapped_column(String(255), nullable=False)
    is_private: Mapped[bool] = mapped_column(Boolean, nullable=False)
    html_url: Mapped[str] = mapped_column(String(500), nullable=False)
    is_archived: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    core_installation_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("github_installations.id", ondelete="SET NULL"), nullable=True
    )
    code_installation_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("github_installations.id", ondelete="SET NULL"), nullable=True
    )
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "github_repo_id",
            name="uq_repositories_org_github_repo",
        ),
    )


class GithubWebhookDelivery(Base):
    """Deduplication and processing log of GitHub webhooks."""

    __tablename__ = "github_webhook_deliveries"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    delivery_id: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    app_kind: Mapped[GithubAppKind] = mapped_column(
        Enum(GithubAppKind, name="github_app_kind", values_callable=lambda e: [m.value for m in e]),
        nullable=False,
    )
    event: Mapped[str] = mapped_column(String(50), nullable=False)
    action: Mapped[str | None] = mapped_column(String(50), nullable=True)
    github_installation_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB().with_variant(String, "sqlite"),
        nullable=False,
        default=dict,
    )
    status: Mapped[WebhookDeliveryStatus] = mapped_column(
        Enum(
            WebhookDeliveryStatus,
            name="webhook_delivery_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=WebhookDeliveryStatus.RECEIVED,
    )
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CodeAccessGrant(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Explicit project-level authorization to read or propose changes on repository code."""

    __tablename__ = "code_access_grants"

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    repository_id: Mapped[UUID] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False
    )
    scope: Mapped[CodeAccessScope] = mapped_column(
        Enum(
            CodeAccessScope,
            name="code_access_scope",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
    )
    granted_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index(
            "ux_code_access_grants_active",
            "project_id",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )
