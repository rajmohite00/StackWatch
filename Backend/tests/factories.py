"""Plain test factory helpers for persisted StackWatch models."""

from __future__ import annotations

import secrets
from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.core.crypto import encrypt_json
from app.core.security import generate_token, hash_password, hash_token
from app.core.time import utcnow
from app.modules.auth.enums import EmailTokenPurpose
from app.modules.auth.models import EmailToken, UserSession
from app.modules.checks.models import SslCheck
from app.modules.deployments.enums import DeploymentSource, DeploymentStatus
from app.modules.deployments.models import Deployment
from app.modules.github.enums import GithubAppKind
from app.modules.github.models import GithubInstallation, Repository
from app.modules.incidents.enums import IncidentSeverity, IncidentStatus, IncidentType
from app.modules.incidents.models import Incident
from app.modules.monitors.enums import HttpMethod, MonitorType
from app.modules.monitors.models import Monitor
from app.modules.notifications.enums import ChannelType
from app.modules.notifications.models import NotificationChannel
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


def make_ssl_check(
    db: Session,
    *,
    monitor: Monitor,
    hostname: str = "example.com",
    is_valid: bool = True,
    days_remaining: int | None = 60,
    serial_number: str = "abc123",
    last_notified_threshold: int | None = None,
) -> SslCheck:
    now = utcnow()
    row = SslCheck(
        monitor_id=monitor.id,
        organization_id=monitor.organization_id,
        hostname=hostname,
        checked_at=now,
        is_valid=is_valid,
        validation_error=None if is_valid else "certificate verify failed",
        issuer="CN=Test CA",
        subject=f"CN={hostname}",
        san=[hostname],
        serial_number=serial_number,
        not_before=now - timedelta(days=30),
        not_after=now + timedelta(days=days_remaining or 60),
        days_remaining=days_remaining,
        last_notified_threshold=last_notified_threshold,
    )
    db.add(row)
    db.flush()
    return row


def make_incident(
    db: Session,
    *,
    project: Project,
    monitor: Monitor | None = None,
    incident_type: IncidentType = IncidentType.MONITOR_DOWN,
    severity: IncidentSeverity = IncidentSeverity.CRITICAL,
    title: str = "Service is down",
    dedup_key: str | None = None,
) -> Incident:
    inc = Incident(
        organization_id=project.organization_id,
        project_id=project.id,
        monitor_id=monitor.id if monitor else None,
        type=incident_type,
        severity=severity,
        status=IncidentStatus.OPEN,
        title=title,
        summary="Consecutive checks failed.",
        dedup_key=dedup_key or f"monitor_down:{secrets.token_hex(6)}",
        opened_at=utcnow(),
    )
    db.add(inc)
    db.flush()
    return inc


def make_notification_channel(
    db: Session,
    *,
    org: Organization,
    created_by: User | None = None,
    name: str = "Ops Alerts",
    channel_type: ChannelType = ChannelType.DISCORD,
) -> NotificationChannel:
    config = (
        {"webhook_url": "https://discord.com/api/webhooks/123456789/secretToken99"}
        if channel_type == ChannelType.DISCORD
        else {
            "recipients": [
                {
                    "email": "ops@example.com",
                    "confirmed": True,
                    "confirmed_at": utcnow().isoformat(),
                    "token_hash": None,
                    "token_expires_at": None,
                }
            ]
        }
    )
    preview = (
        "https://discord.com/api/webhooks/123456789/••••en99"
        if channel_type == ChannelType.DISCORD
        else "o***@example.com"
    )
    ch = NotificationChannel(
        organization_id=org.id,
        type=channel_type,
        name=name,
        config_encrypted=encrypt_json(config),
        config_preview=preview,
        events=["incident.opened", "incident.resolved", "ssl.expiring"],
        project_ids=None,
        enabled=True,
        created_by_user_id=created_by.id if created_by else None,
    )
    db.add(ch)
    db.flush()
    return ch


def make_github_installation(
    db: Session,
    *,
    org: Organization,
    installed_by: User | None = None,
    app_kind: GithubAppKind = GithubAppKind.CORE,
    github_installation_id: int = 777001,
) -> GithubInstallation:
    inst = GithubInstallation(
        organization_id=org.id,
        app_kind=app_kind,
        github_installation_id=github_installation_id,
        account_login="acme",
        account_type="Organization",
        account_github_id=5001,
        repository_selection="selected",
        permissions={"metadata": "read", "deployments": "read"},
        installed_by_user_id=installed_by.id if installed_by else None,
    )
    db.add(inst)
    db.flush()
    return inst


def make_repository(
    db: Session,
    *,
    org: Organization,
    core_installation: GithubInstallation | None = None,
    code_installation: GithubInstallation | None = None,
    github_repo_id: int = 9001001,
    full_name: str = "acme/checkout-api",
) -> Repository:
    repo = Repository(
        organization_id=org.id,
        github_repo_id=github_repo_id,
        full_name=full_name,
        default_branch="main",
        is_private=False,
        html_url=f"https://github.com/{full_name}",
        is_archived=False,
        core_installation_id=core_installation.id if core_installation else None,
        code_installation_id=code_installation.id if code_installation else None,
    )
    db.add(repo)
    db.flush()
    return repo


def make_deployment(
    db: Session,
    *,
    project: Project,
    repository: Repository | None = None,
    source: DeploymentSource = DeploymentSource.API,
    external_id: str | None = None,
    status: DeploymentStatus = DeploymentStatus.SUCCESS,
) -> Deployment:
    now = utcnow()
    dep = Deployment(
        organization_id=project.organization_id,
        project_id=project.id,
        repository_id=repository.id if repository else None,
        source=source,
        external_id=external_id or f"run-{secrets.token_hex(4)}",
        environment=project.environment,
        status=status,
        commit_sha="3f9a1c2b7d4e5f60718293a4b5c6d7e8f9012345",
        commit_message="Release build",
        commit_author="developer",
        ref="main",
        html_url="https://github.com/acme/checkout-api/actions/runs/1",
        started_at=now - timedelta(minutes=2),
        finished_at=now,
    )
    db.add(dep)
    db.flush()
    return dep
