"""Integration tests for monitor dispatching, SKIP LOCKED, and partition management."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.checks import queries as check_queries
from app.modules.checks import service as checks_service
from app.modules.checks.enums import CheckErrorKind
from app.modules.checks.models import CheckResult
from app.modules.checks.service import ExecutedCheck
from app.modules.comparisons.enums import ComparisonPhase, ComparisonVerdict
from app.modules.comparisons.models import DeploymentComparison
from app.modules.deployments.enums import DeploymentStatus
from app.modules.deployments.service import resolve_deployment_verdicts
from app.modules.incidents.models import Incident
from app.modules.monitors.enums import MonitorStatus
from app.workers.maintenance import manage_check_partitions
from tests.factories import (
    make_deployment,
    make_monitor,
    make_org,
    make_project,
    make_user,
)


@pytest.mark.db
def test_dispatch_due_skips_paused_and_advances_next_check(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = make_user(db_session, email="mon@example.com")
    org = make_org(db_session, owner=owner)
    proj = make_project(db_session, org=org)

    due_mon = make_monitor(db_session, project=proj, name="Due")
    due_mon.next_check_at = utcnow() - timedelta(seconds=30)

    paused_mon = make_monitor(db_session, project=proj, name="Paused")
    paused_mon.status = MonitorStatus.PAUSED
    paused_mon.next_check_at = utcnow() - timedelta(seconds=30)
    db_session.flush()

    dispatched: list[str] = []
    monkeypatch.setattr(
        "app.modules.checks.service.celery_app.send_task",
        lambda name, args=None, **kw: dispatched.append(str(args[0])),
    )

    count = checks_service.dispatch_due_checks(db_session)
    assert count >= 1
    assert str(due_mon.id) in dispatched
    assert str(paused_mon.id) not in dispatched


@pytest.mark.db
def test_manage_partitions_creates_upcoming(db_session: Session) -> None:
    res = manage_check_partitions(db_session)
    assert res["created"] == 8


@pytest.mark.db
def test_run_check_opens_incident_and_correlates_recent_deployment(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = make_user(db_session, email="failcheck@example.com")
    org = make_org(db_session, owner=owner)
    proj = make_project(db_session, org=org)
    dep = make_deployment(db_session, project=proj, status=DeploymentStatus.SUCCESS)
    mon = make_monitor(db_session, project=proj, name="Failing Monitor")
    mon.failure_threshold = 1
    db_session.flush()

    now = utcnow()
    monkeypatch.setattr(
        "app.modules.checks.service.execute_http_check",
        lambda **kwargs: ExecutedCheck(
            checked_at=now,
            success=False,
            status_code=503,
            response_time_ms=120,
            dns_ms=10,
            connect_ms=20,
            tls_ms=30,
            ttfb_ms=50,
            response_size_bytes=128,
            resolved_ip="93.184.216.34",
            error_kind=CheckErrorKind.HTTP_STATUS,
            error_message="HTTP 503",
            assertion_failures=None,
            response_snippet="Service Unavailable",
        ),
    )
    monkeypatch.setattr(
        "app.modules.checks.service.celery_app.send_task",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "app.modules.incidents.service.celery_app.send_task",
        lambda *args, **kwargs: None,
    )

    checks_service.run_check(db_session, mon.id, now, attempt=1)

    inc = db_session.query(Incident).filter(Incident.monitor_id == mon.id).one()
    assert inc.deployment_id == dep.id


@pytest.mark.db
def test_resolve_deployment_verdicts_handles_postgres_enum(db_session: Session) -> None:
    owner = make_user(db_session, email="verdict@example.com")
    org = make_org(db_session, owner=owner)
    proj = make_project(db_session, org=org)
    dep = make_deployment(db_session, project=proj, status=DeploymentStatus.SUCCESS)
    mon = make_monitor(db_session, project=proj, name="Verdict Monitor")
    now = utcnow()

    comp = DeploymentComparison(
        organization_id=org.id,
        deployment_id=dep.id,
        monitor_id=mon.id,
        phase=ComparisonPhase.FINAL,
        before_start=now - timedelta(hours=2),
        before_end=now - timedelta(hours=1),
        after_start=now - timedelta(minutes=60),
        after_end=now,
        before_stats={},
        after_stats={},
        verdict=ComparisonVerdict.REGRESSED,
        reasons=[],
        evaluated_at=now,
    )
    db_session.add(comp)
    db_session.flush()

    verdicts = resolve_deployment_verdicts(db_session, [dep])
    assert verdicts[dep.id] == "regressed"


@pytest.mark.db
def test_uptime_windows_and_90d_include_unrolled_checks(db_session: Session) -> None:
    owner = make_user(db_session, email="uptime@example.com")
    org = make_org(db_session, owner=owner)
    proj = make_project(db_session, org=org)
    mon = make_monitor(db_session, project=proj, name="Live Uptime")
    now = utcnow()

    db_session.add(
        CheckResult(
            checked_at=now,
            monitor_id=mon.id,
            organization_id=org.id,
            scheduled_at=now,
            region="us-east",
            attempt=1,
            in_maintenance=False,
            success=True,
            status_code=200,
            response_time_ms=80,
        )
    )
    db_session.flush()

    h24, d7, d30 = check_queries.compute_project_uptime_windows(db_session, monitor_ids=[mon.id])
    assert h24 == 100.0
    assert d7 == 100.0
    assert d30 == 100.0

    days = check_queries.get_90d_uptime_days(db_session, monitor_ids=[mon.id], tz_name="UTC")
    assert days[-1]["uptime_pct"] == 100.0
