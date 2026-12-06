"""PostgreSQL-backed integration tests for Phase 6 (comparisons and incident correlation)."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.checks.models import CheckResult
from app.modules.comparisons.enums import ComparisonPhase, ComparisonVerdict
from app.modules.comparisons.service import evaluate_deployment
from app.modules.incidents.enums import IncidentSeverity, IncidentType
from app.modules.incidents.models import Incident
from tests.factories import make_deployment, make_monitor, make_org, make_project, make_user


@pytest.mark.db
def test_ac_13_1_and_14_1_comparison_detects_latency_regression_and_opens_incident(
    db_session: Session,
) -> None:
    owner = make_user(db_session)
    org = make_org(db_session, owner=owner)
    project = make_project(db_session, org=org)
    monitor = make_monitor(db_session, project=project)

    now = utcnow()
    deploy_time = now - timedelta(minutes=65)
    dep = make_deployment(db_session, project=project)
    dep.finished_at = deploy_time
    db_session.flush()

    # 25 baseline checks before deploy (~150 ms)
    for idx in range(25):
        checked_at = deploy_time - timedelta(minutes=10 + idx)
        db_session.add(
            CheckResult(
                checked_at=checked_at,
                monitor_id=monitor.id,
                organization_id=org.id,
                scheduled_at=checked_at,
                attempt=1,
                success=True,
                status_code=200,
                response_time_ms=150,
            )
        )

    # 25 post-deploy checks (~450 ms -> > 1.30x AND > +100ms)
    for idx in range(25):
        checked_at = deploy_time + timedelta(minutes=1 + idx)
        db_session.add(
            CheckResult(
                checked_at=checked_at,
                monitor_id=monitor.id,
                organization_id=org.id,
                scheduled_at=checked_at,
                attempt=1,
                success=True,
                status_code=200,
                response_time_ms=450,
            )
        )
    db_session.flush()

    rows = evaluate_deployment(db_session, deployment_id=dep.id, phase=ComparisonPhase.FINAL)
    assert len(rows) == 1
    assert rows[0].verdict == ComparisonVerdict.REGRESSED
    assert any(r["rule"] == "R2_p95_latency" for r in rows[0].reasons)

    inc = db_session.scalar(
        select(Incident).where(Incident.dedup_key == f"performance_regression:{dep.id}")
    )
    assert inc is not None
    assert inc.type == IncidentType.PERFORMANCE_REGRESSION
    assert inc.severity == IncidentSeverity.MAJOR
    assert inc.deployment_id == dep.id
