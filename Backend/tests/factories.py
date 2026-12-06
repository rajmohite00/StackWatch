"""Plain test factory helpers for persisted StackWatch models."""

from __future__ import annotations

import secrets
from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.core.security import generate_token, hash_password, hash_token
from app.core.time import utcnow
from app.modules.auth.enums import EmailTokenPurpose
from app.modules.auth.models import EmailToken, UserSession
from app.modules.monitors.enums import HttpMethod, MonitorType
from app.modules.monitors.models import Monitor
from app.modules.organizations.enums import MembershipRole
from app.modules.organizations.models import Invitation, Membership, Organization
from app.modules.projects.models import Project, ProjectDeployToken
from app.modules.users.models import User


def make_user(
    db: Session,
    *,
    email: str | None = None,
    password: str = "StrongPassphrase#2026",
    full_name: str = "Test User",
    verified: bool = True,
) -> User:
    suffix = secrets.token_hex(4)
    user = User(
        email=(email or f"user-{suffix}@example.com").lower(),
        password_hash=hash_password(password),
        full_name=full_name,
        email_verified_at=utcnow() if verified else None,
    )
    db.add(user)
    db.flush()
    return user


def make_org(
    db: Session,
    *,
    owner: User,
    name: str = "Acme Corp",
    slug: str | None = None,
    is_personal: bool = False,
    limits: dict[str, Any] | None = None,
) -> Organization:
    org = Organization(
        name=name,
        slug=slug or f"org-{secrets.token_hex(4)}",
        is_personal=is_personal,
        limits=limits or {},
        created_by_user_id=owner.id,
    )
    db.add(org)
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=owner.id, role=MembershipRole.OWNER))
    db.flush()
    return org


def make_membership(
    db: Session,
    *,
    org: Organization,
    user: User,
    role: MembershipRole = MembershipRole.MEMBER,
) -> Membership:
    membership = Membership(organization_id=org.id, user_id=user.id, role=role)
    db.add(membership)
    db.flush()
    return membership


def make_invitation(
    db: Session,
    *,
    org: Organization,
    email: str,
    role: MembershipRole = MembershipRole.MEMBER,
    invited_by: User | None = None,
) -> tuple[Invitation, str]:
    raw_token = generate_token(32)
    inv = Invitation(
        organization_id=org.id,
        email=email.lower(),
        role=role,
        token_hash=hash_token(raw_token),
        invited_by_user_id=invited_by.id if invited_by else None,
        expires_at=utcnow() + timedelta(days=7),
    )
    db.add(inv)
    db.flush()
    return inv, raw_token


def make_session(db: Session, *, user: User) -> tuple[UserSession, str]:
    now = utcnow()
    raw_token = generate_token(32)
    sess = UserSession(
        user_id=user.id,
        token_hash=hash_token(raw_token),
        created_at=now,
        last_seen_at=now,
        expires_at=now + timedelta(days=30),
    )
    db.add(sess)
    db.flush()
    return sess, raw_token


def make_email_token(
    db: Session,
    *,
    user: User,
    purpose: EmailTokenPurpose,
    ttl_minutes: int = 30,
) -> tuple[EmailToken, str]:
    raw_token = generate_token(32)
    tok = EmailToken(
        user_id=user.id,
        purpose=purpose,
        token_hash=hash_token(raw_token),
        expires_at=utcnow() + timedelta(minutes=ttl_minutes),
    )
    db.add(tok)
    db.flush()
    return tok, raw_token


def make_project(
    db: Session,
    *,
    org: Organization,
    name: str = "Demo Shop",
    slug: str | None = None,
    production_url: str | None = "https://shop.example.com",
    environment: str = "production",
) -> Project:
    project = Project(
        organization_id=org.id,
        name=name,
        slug=slug or f"proj-{secrets.token_hex(4)}",
        production_url=production_url,
        environment=environment,
    )
    db.add(project)
    db.flush()
    return project


def make_deploy_token(
    db: Session,
    *,
    project: Project,
    created_by: User | None = None,
    name: str = "GitHub Actions",
) -> tuple[ProjectDeployToken, str]:
    prefix = secrets.token_hex(4)
    plaintext = f"swd_{prefix}_{generate_token(24)}"
    tok = ProjectDeployToken(
        organization_id=project.organization_id,
        project_id=project.id,
        name=name,
        token_prefix=prefix,
        token_hash=hash_token(plaintext),
        created_by_user_id=created_by.id if created_by else None,
    )
    db.add(tok)
    db.flush()
    return tok, plaintext


def make_monitor(
    db: Session,
    *,
    project: Project,
    name: str = "Homepage",
    monitor_type: MonitorType = MonitorType.HTTP,
    url: str = "https://example.com/health",
    interval_seconds: int = 60,
) -> Monitor:
    monitor = Monitor(
        organization_id=project.organization_id,
        project_id=project.id,
        name=name,
        type=monitor_type,
        url=url,
        method=HttpMethod.GET,
        expected_status_codes="200-399" if monitor_type == MonitorType.HTTP else "200-299",
        assertions=[],
        interval_seconds=interval_seconds,
        next_check_at=utcnow(),
    )
    db.add(monitor)
    db.flush()
    return monitor
