"""Database queries for GitHub App installations, repositories, and webhook deliveries."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.modules.github.enums import GithubAppKind
from app.modules.github.models import (
    CodeAccessGrant,
    GithubInstallation,
    GithubWebhookDelivery,
    Repository,
)
from app.modules.organizations.models import Membership, Organization


def list_installations_for_org(db: Session, org_id: UUID) -> list[GithubInstallation]:
    """List non-removed GitHub installations linked to an organization."""
    stmt = (
        select(GithubInstallation)
        .where(
            GithubInstallation.organization_id == org_id,
            GithubInstallation.removed_at.is_(None),
        )
        .order_by(GithubInstallation.created_at.asc())
    )
    return list(db.scalars(stmt).all())


def get_installation_for_user(
    db: Session, *, installation_id: UUID, user_id: UUID
) -> tuple[GithubInstallation, Organization, Membership] | None:
    """Return (installation, organization, membership) if user belongs to owning org."""
    stmt = (
        select(GithubInstallation, Organization, Membership)
        .join(Organization, Organization.id == GithubInstallation.organization_id)
        .join(Membership, Membership.organization_id == Organization.id)
        .where(
            GithubInstallation.id == installation_id,
            GithubInstallation.removed_at.is_(None),
            Membership.user_id == user_id,
            Organization.deleted_at.is_(None),
        )
    )
    row = db.execute(stmt).first()
    if row is None:
        return None
    return row[0], row[1], row[2]


def get_installation_by_external_id(
    db: Session, *, app_kind: GithubAppKind, github_installation_id: int
) -> GithubInstallation | None:
    """Find a GitHub installation record by (app_kind, github_installation_id)."""
    stmt = select(GithubInstallation).where(
        GithubInstallation.app_kind == app_kind,
        GithubInstallation.github_installation_id == github_installation_id,
    )
    return db.scalar(stmt)


def count_repositories_for_installation(db: Session, installation_id: UUID) -> int:
    """Count active repositories covered by an installation."""
    stmt = (
        select(func.count())
        .select_from(Repository)
        .where(
            Repository.removed_at.is_(None),
            or_(
                Repository.core_installation_id == installation_id,
                Repository.code_installation_id == installation_id,
            ),
        )
    )
    return int(db.scalar(stmt) or 0)


def list_repositories_for_installation(db: Session, installation_id: UUID) -> list[Repository]:
    """List active repositories covered by a linked GitHub installation."""
    stmt = (
        select(Repository)
        .where(
            Repository.removed_at.is_(None),
            or_(
                Repository.core_installation_id == installation_id,
                Repository.code_installation_id == installation_id,
            ),
        )
        .order_by(Repository.full_name.asc())
    )
    return list(db.scalars(stmt).all())


def get_webhook_delivery_by_id(db: Session, delivery_id: str) -> GithubWebhookDelivery | None:
    """Fetch a stored GitHub webhook delivery by its X-GitHub-Delivery header."""
    stmt = select(GithubWebhookDelivery).where(GithubWebhookDelivery.delivery_id == delivery_id)
    return db.scalar(stmt)


def get_active_grant_for_project(db: Session, project_id: UUID) -> CodeAccessGrant | None:
    """Return active non-revoked code access grant for a project, if any."""
    stmt = select(CodeAccessGrant).where(
        CodeAccessGrant.project_id == project_id,
        CodeAccessGrant.revoked_at.is_(None),
    )
    return db.scalar(stmt)


def list_active_grants_for_repositories(
    db: Session, repository_ids: list[UUID]
) -> list[CodeAccessGrant]:
    """Return all active code access grants referencing the given repositories."""
    if not repository_ids:
        return []
    stmt = select(CodeAccessGrant).where(
        CodeAccessGrant.repository_id.in_(repository_ids),
        CodeAccessGrant.revoked_at.is_(None),
    )
    return list(db.scalars(stmt).all())
