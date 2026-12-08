"""FastAPI shared dependencies for settings, Redis, session auth, and org roles."""

from __future__ import annotations

import ipaddress
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from uuid import UUID

from fastapi import Depends, Request
from redis import Redis
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db, set_rls_context
from app.core.errors import BadRequestError, ForbiddenError, NotFoundError, UnauthenticatedError
from app.modules.audit.schemas import AuditRequestContext
from app.modules.auth import service as auth_service
from app.modules.auth.models import UserSession
from app.modules.deployments import queries as deployment_queries
from app.modules.deployments.models import Deployment
from app.modules.github import queries as github_queries
from app.modules.github.models import GithubInstallation
from app.modules.incidents import queries as incident_queries
from app.modules.incidents.models import Incident
from app.modules.monitors.models import Monitor
from app.modules.notifications import queries as notification_queries
from app.modules.notifications.models import NotificationChannel
from app.modules.organizations import queries as org_queries
from app.modules.organizations.enums import MembershipRole, has_min_role
from app.modules.organizations.models import Membership, Organization
from app.modules.projects import queries as project_queries
from app.modules.projects.models import Project
from app.modules.users.models import User


@dataclass(frozen=True, slots=True)
class AuthContext:
    """Resolved authenticated user and session."""

    user: User
    session: UserSession


@dataclass(frozen=True, slots=True)
class OrgContext:
    """Resolved organization and current user's membership."""

    organization: Organization
    membership: Membership
    user: User


@dataclass(frozen=True, slots=True)
class ProjectContext:
    """Resolved project and current user's organization membership."""

    project: Project
    membership: Membership
    user: User


@dataclass(frozen=True, slots=True)
class MonitorContext:
    """Resolved monitor and current user's organization membership."""

    monitor: Monitor
    membership: Membership
    user: User


@dataclass(frozen=True, slots=True)
class IncidentContext:
    """Resolved incident, organization, and current user's membership."""

    incident: Incident
    organization: Organization
    membership: Membership
    user: User


@dataclass(frozen=True, slots=True)
class ChannelContext:
    """Resolved notification channel, organization, and current user's membership."""

    channel: NotificationChannel
    organization: Organization
    membership: Membership
    user: User


@dataclass(frozen=True, slots=True)
class GithubInstallationContext:
    """Resolved GitHub installation, organization, and current user's membership."""

    installation: GithubInstallation
    organization: Organization
    membership: Membership
    user: User


@dataclass(frozen=True, slots=True)
class DeploymentContext:
    """Resolved deployment, organization, and current user's membership."""

    deployment: Deployment
    organization: Organization
    membership: Membership
    user: User


@lru_cache(maxsize=1)
def get_redis_client() -> Redis:
    """Return a cached synchronous Redis client."""
    settings = get_settings()
    return Redis.from_url(settings.redis_url, decode_responses=True)


def get_redis(request: Request) -> Redis | None:
    """Return the application Redis client, or None when Redis is not configured.

    On Render free tier REDIS_URL is intentionally empty. Redis.from_url("") raises
    ValueError, which crashed every endpoint depending on this (e.g. /auth/login)
    with a 500 that had no CORS headers — the browser showed it as a CORS error.
    Callers (auth service, rate limiter) already treat None as "Redis disabled".
    """
    client: Redis | None = getattr(request.app.state, "redis", None)
    if client is not None:
        return client
    if hasattr(request.app.state, "redis"):
        # Startup already tried REDIS_URL and it failed (wrong password, deleted
        # Upstash DB, ...). Don't retry a broken Redis on every request.
        return None
    if not (get_settings().redis_url or "").strip():
        return None
    try:
        return get_redis_client()
    except ValueError:
        return None


def get_app_settings() -> Settings:
    """FastAPI dependency returning cached settings."""
    return get_settings()


def get_request_context(request: Request) -> AuditRequestContext:
    """Extract client IP, user agent, and request ID for audit logging."""
    raw_ip = request.client.host if request.client else None
    ip: str | None = None
    if raw_ip:
        try:
            ip = str(ipaddress.ip_address(raw_ip))
        except ValueError:
            ip = None
    return AuditRequestContext(
        ip_address=ip,
        user_agent=request.headers.get("User-Agent"),
        request_id=getattr(request.state, "request_id", None),
    )


def get_auth_context(
    request: Request,
    db: Session = Depends(get_db),
) -> AuthContext:
    """Resolve the current authenticated session and user from sw_session cookie."""
    raw_token = request.cookies.get("sw_session")
    if not raw_token:
        raise UnauthenticatedError()
    session, user = auth_service.resolve_session(db, raw_token)
    set_rls_context(db, user_id=user.id)
    return AuthContext(user=user, session=session)


def get_current_user(auth: AuthContext = Depends(get_auth_context)) -> User:
    """Return the currently authenticated user."""
    return auth.user


def get_current_verified_user(user: User = Depends(get_current_user)) -> User:
    """Require that the authenticated user has verified their email address."""
    if not user.email_verified:
        raise BadRequestError(
            code="email_not_verified",
            message="Please verify your email address before performing this action.",
        )
    return user


def require_org_role(min_role: MembershipRole) -> Callable[..., OrgContext]:
    """Dependency verifying org membership with at least min_role (foreign org -> 404)."""

    def _dependency(
        org_id: UUID,
        db: Session = Depends(get_db),
        user: User = Depends(get_current_user),
    ) -> OrgContext:
        resolved = org_queries.get_org_membership(db, organization_id=org_id, user_id=user.id)
        if resolved is None:
            raise NotFoundError("Organization not found.")
        org, membership = resolved
        if not has_min_role(membership.role, min_role):
            raise ForbiddenError()
        set_rls_context(db, organization_id=org.id, user_id=user.id)
        return OrgContext(organization=org, membership=membership, user=user)

    return _dependency


def load_project_for_user(min_role: MembershipRole) -> Callable[..., ProjectContext]:
    """Dependency loading an active project joined with the current user's membership."""

    def _dependency(
        project_id: UUID,
        db: Session = Depends(get_db),
        user: User = Depends(get_current_user),
    ) -> ProjectContext:
        resolved = project_queries.get_project_for_user(db, project_id=project_id, user_id=user.id)
        if resolved is None:
            raise NotFoundError("Project not found.")
        project, membership = resolved
        if not has_min_role(membership.role, min_role):
            raise ForbiddenError()
        set_rls_context(db, organization_id=project.organization_id, user_id=user.id)
        return ProjectContext(project=project, membership=membership, user=user)

    return _dependency


def load_monitor_for_user(min_role: MembershipRole) -> Callable[..., MonitorContext]:
    """Dependency loading an active monitor joined with the current user's membership."""

    def _dependency(
        monitor_id: UUID,
        db: Session = Depends(get_db),
        user: User = Depends(get_current_user),
    ) -> MonitorContext:
        row = db.execute(
            select(Monitor, Membership)
            .join(Membership, Membership.organization_id == Monitor.organization_id)
            .where(
                Monitor.id == monitor_id,
                Monitor.deleted_at.is_(None),
                Membership.user_id == user.id,
            )
        ).first()
        if row is None:
            raise NotFoundError("Monitor not found.")
        monitor, membership = row[0], row[1]
        if not has_min_role(membership.role, min_role):
            raise ForbiddenError()
        set_rls_context(db, organization_id=monitor.organization_id, user_id=user.id)
        return MonitorContext(monitor=monitor, membership=membership, user=user)

    return _dependency


def load_incident_for_user(min_role: MembershipRole) -> Callable[..., IncidentContext]:
    """Dependency loading an incident joined with the current user's org membership."""

    def _dependency(
        incident_id: UUID,
        db: Session = Depends(get_db),
        user: User = Depends(get_current_user),
    ) -> IncidentContext:
        resolved = incident_queries.get_incident_for_user(
            db, incident_id=incident_id, user_id=user.id
        )
        if resolved is None:
            raise NotFoundError("Incident not found.")
        incident, org, membership = resolved
        if not has_min_role(membership.role, min_role):
            raise ForbiddenError()
        set_rls_context(db, organization_id=org.id, user_id=user.id)
        return IncidentContext(
            incident=incident,
            organization=org,
            membership=membership,
            user=user,
        )

    return _dependency


def load_channel_for_user(min_role: MembershipRole) -> Callable[..., ChannelContext]:
    """Dependency loading a notification channel joined with user's org membership."""

    def _dependency(
        channel_id: UUID,
        db: Session = Depends(get_db),
        user: User = Depends(get_current_user),
    ) -> ChannelContext:
        resolved = notification_queries.get_channel_for_user(
            db, channel_id=channel_id, user_id=user.id
        )
        if resolved is None:
            raise NotFoundError("Notification channel not found.")
        channel, membership = resolved
        org = db.get(Organization, channel.organization_id)
        if org is None or org.deleted_at is not None:
            raise NotFoundError("Notification channel not found.")
        if not has_min_role(membership.role, min_role):
            raise ForbiddenError()
        set_rls_context(db, organization_id=org.id, user_id=user.id)
        return ChannelContext(
            channel=channel,
            organization=org,
            membership=membership,
            user=user,
        )

    return _dependency


def load_github_installation_for_user(
    min_role: MembershipRole,
) -> Callable[..., GithubInstallationContext]:
    """Dependency loading a linked GitHub installation joined with user's org membership."""

    def _dependency(
        installation_id: UUID,
        db: Session = Depends(get_db),
        user: User = Depends(get_current_user),
    ) -> GithubInstallationContext:
        resolved = github_queries.get_installation_for_user(
            db, installation_id=installation_id, user_id=user.id
        )
        if resolved is None:
            raise NotFoundError("GitHub installation not found.")
        installation, org, membership = resolved
        if not has_min_role(membership.role, min_role):
            raise ForbiddenError()
        set_rls_context(db, organization_id=org.id, user_id=user.id)
        return GithubInstallationContext(
            installation=installation,
            organization=org,
            membership=membership,
            user=user,
        )

    return _dependency


def load_deployment_for_user(min_role: MembershipRole) -> Callable[..., DeploymentContext]:
    """Dependency loading a deployment joined with user's org membership."""

    def _dependency(
        deployment_id: UUID,
        db: Session = Depends(get_db),
        user: User = Depends(get_current_user),
    ) -> DeploymentContext:
        resolved = deployment_queries.get_deployment_for_user(
            db, deployment_id=deployment_id, user_id=user.id
        )
        if resolved is None:
            raise NotFoundError("Deployment not found.")
        deployment, org, membership = resolved
        if not has_min_role(membership.role, min_role):
            raise ForbiddenError()
        set_rls_context(db, organization_id=org.id, user_id=user.id)
        return DeploymentContext(
            deployment=deployment,
            organization=org,
            membership=membership,
            user=user,
        )

    return _dependency


def load_users_map(db: Session, user_ids: set[UUID]) -> dict[UUID, User]:
    """Load multiple users by ID in a single query for route serialization."""
    if not user_ids:
        return {}
    rows = db.scalars(select(User).where(User.id.in_(list(user_ids)))).all()
    return {row.id: row for row in rows}


require_org_admin = require_org_role(MembershipRole.ADMIN)
