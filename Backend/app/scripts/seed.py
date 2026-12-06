"""Development database seed script (refuses to run in production)."""

from __future__ import annotations

import sys
from datetime import timedelta

from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.security import hash_password
from app.core.time import utcnow
from app.modules.ai import models as _ai_models  # noqa: F401
from app.modules.ai.enums import AnalysisTrigger, JobStatus
from app.modules.ai.models import AiAnalysis
from app.modules.ai.providers.fake import FakeLLMProvider
from app.modules.ai.service import run_analysis
from app.modules.audit import models as _audit_models  # noqa: F401
from app.modules.auth import models as _auth_models  # noqa: F401
from app.modules.checks import models as _check_models  # noqa: F401
from app.modules.checks.enums import CheckErrorKind
from app.modules.checks.models import CheckResult
from app.modules.comparisons import models as _comparison_models  # noqa: F401
from app.modules.deployments import models as _deployment_models  # noqa: F401
from app.modules.deployments.enums import DeploymentSource, DeploymentStatus
from app.modules.deployments.models import Deployment
from app.modules.github import models as _github_models  # noqa: F401
from app.modules.incidents import models as _incident_models  # noqa: F401
from app.modules.incidents.enums import (
    IncidentResolution,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
)
from app.modules.incidents.models import Incident, IncidentEvent
from app.modules.monitors import models as _monitor_models  # noqa: F401
from app.modules.monitors.enums import HttpMethod, MonitorState, MonitorStatus, MonitorType
from app.modules.monitors.models import Monitor
from app.modules.notifications import models as _notification_models  # noqa: F401
from app.modules.organizations.enums import MembershipRole
from app.modules.organizations.models import Membership, Organization
from app.modules.projects.models import Project
from app.modules.users.models import User
from app.workers.maintenance import manage_check_partitions

DEV_ADMIN_EMAIL = "admin@stackwatch.local"


def main() -> int:
    settings = get_settings()
    if settings.app_env == "production":
        print("Refusing to run seed script in production.", file=sys.stderr)
        return 1

    seed_password = settings.seed_user_password.get_secret_value().strip()
    if len(seed_password) < 10:
        print("SEED_USER_PASSWORD must be at least 10 characters.", file=sys.stderr)
        return 1

    with session_scope() as db:
        user = db.scalar(select(User).where(User.email == DEV_ADMIN_EMAIL))
        if user is None:
            user = User(
                email=DEV_ADMIN_EMAIL,
                password_hash=hash_password(seed_password),
                full_name="StackWatch Dev",
                email_verified_at=utcnow(),
            )
            db.add(user)
            db.flush()

        org = db.scalar(
            select(Organization).where(
                Organization.slug == "acme-dev",
                Organization.deleted_at.is_(None),
            )
        )
        if org is None:
            org = Organization(
                name="Acme Dev",
                slug="acme-dev",
                is_personal=False,
                created_by_user_id=user.id,
            )
            db.add(org)
            db.flush()

        membership = db.scalar(
            select(Membership).where(
                Membership.organization_id == org.id,
                Membership.user_id == user.id,
            )
        )
        if membership is None:
            db.add(
                Membership(
                    organization_id=org.id,
                    user_id=user.id,
                    role=MembershipRole.OWNER,
                )
            )
            db.flush()

        project = db.scalar(
            select(Project).where(
                Project.organization_id == org.id,
                Project.slug == "web-app",
                Project.deleted_at.is_(None),
            )
        )
        if project is None:
            project = Project(
                organization_id=org.id,
                name="Web App",
                slug="web-app",
                production_url="https://example.com",
                environment="production",
            )
            db.add(project)
            db.flush()

        monitor = db.scalar(
            select(Monitor).where(
                Monitor.project_id == project.id,
                Monitor.deleted_at.is_(None),
            )
        )
        now = utcnow()
        if monitor is None:
            monitor = Monitor(
                organization_id=org.id,
                project_id=project.id,
                name="Homepage Health",
                type=MonitorType.HTTP,
                url="https://example.com/health",
                method=HttpMethod.GET,
                expected_status_codes="200-299",
                interval_seconds=60,
                timeout_ms=10000,
                status=MonitorStatus.ACTIVE,
                current_state=MonitorState.UP,
                next_check_at=now + timedelta(minutes=1),
                last_checked_at=now - timedelta(minutes=1),
            )
            db.add(monitor)
            db.flush()

        has_dep = db.scalar(
            select(Deployment.id).where(Deployment.project_id == project.id).limit(1)
        )
        dep: Deployment | None = None
        if has_dep is None:
            dep = Deployment(
                organization_id=org.id,
                project_id=project.id,
                source=DeploymentSource.API,
                external_id="seed-deploy-104",
                environment="production",
                status=DeploymentStatus.SUCCESS,
                commit_sha="a1b2c3d4e5f60000000000000000000000000104",
                commit_message="Optimize checkout database query pool",
                commit_author="StackWatch Dev",
                ref="main",
                started_at=now - timedelta(minutes=25),
                finished_at=now - timedelta(minutes=23),
            )
            db.add(dep)
            db.flush()

        has_inc = db.scalar(select(Incident.id).where(Incident.project_id == project.id).limit(1))
        if has_inc is None:
            manage_check_partitions(db)
            db.add(
                CheckResult(
                    checked_at=now - timedelta(minutes=20),
                    monitor_id=monitor.id,
                    organization_id=org.id,
                    scheduled_at=now - timedelta(minutes=20),
                    attempt=1,
                    success=False,
                    status_code=502,
                    response_time_ms=1420,
                    ttfb_ms=1380,
                    error_kind=CheckErrorKind.HTTP_STATUS,
                    error_message="Unexpected 502 Bad Gateway from upstream",
                    response_snippet='{"error":"upstream timeout"}',
                )
            )
            open_inc = Incident(
                organization_id=org.id,
                project_id=project.id,
                monitor_id=monitor.id,
                deployment_id=dep.id if dep else None,
                type=IncidentType.MONITOR_DOWN,
                severity=IncidentSeverity.CRITICAL,
                status=IncidentStatus.OPEN,
                title="Homepage Health returning HTTP 502",
                summary="Consecutive health checks returned 502 Bad Gateway after deploy #104.",
                dedup_key=f"seed:monitor:{monitor.id}:open",
                opened_at=now - timedelta(minutes=18),
            )
            resolved_inc = Incident(
                organization_id=org.id,
                project_id=project.id,
                monitor_id=monitor.id,
                type=IncidentType.PERFORMANCE_REGRESSION,
                severity=IncidentSeverity.MINOR,
                status=IncidentStatus.RESOLVED,
                title="Elevated p95 latency on Homepage Health",
                summary="Transient latency spike resolved after pool warmup.",
                dedup_key=f"seed:monitor:{monitor.id}:resolved",
                opened_at=now - timedelta(days=1, hours=2),
                resolved_at=now - timedelta(days=1, hours=1, minutes=40),
                resolution=IncidentResolution.AUTO,
            )
            db.add_all([open_inc, resolved_inc])
            db.flush()
            db.add_all(
                [
                    IncidentEvent(
                        incident_id=open_inc.id,
                        kind="opened",
                        data={"status_code": 502, "error_kind": "http_status"},
                        created_at=now - timedelta(minutes=18),
                    ),
                    IncidentEvent(
                        incident_id=resolved_inc.id,
                        kind="opened",
                        data={"severity": "minor"},
                        created_at=now - timedelta(days=1, hours=2),
                    ),
                    IncidentEvent(
                        incident_id=resolved_inc.id,
                        kind="resolved",
                        data={"resolution": "auto", "reason": "Latency returned to baseline."},
                        created_at=now - timedelta(days=1, hours=1, minutes=40),
                    ),
                ]
            )
            db.flush()

            analysis = AiAnalysis(
                organization_id=org.id,
                incident_id=open_inc.id,
                status=JobStatus.QUEUED,
                trigger=AnalysisTrigger.AUTO,
                requested_by_user_id=None,
                used_source_code=False,
                provider="fake",
                model="stackwatch-fake-v1",
                prompt_version="rca-1.0",
            )
            db.add(analysis)
            db.flush()
            run_analysis(db, analysis_id=analysis.id, provider_override=FakeLLMProvider())

    print(f"Seeded dev account: {DEV_ADMIN_EMAIL} (org: acme-dev)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
