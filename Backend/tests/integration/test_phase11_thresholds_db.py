"""PostgreSQL-backed integration tests for Phase 11.8 per-project thresholds (AC-29.1)."""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.checks.models import CheckResult
from app.modules.comparisons.enums import ComparisonPhase, ComparisonVerdict
from app.modules.comparisons.service import evaluate_deployment
from app.modules.deployments.enums import DeploymentSource, DeploymentStatus
from app.modules.deployments.models import Deployment
from app.modules.organizations.enums import MembershipRole
from app.workers.maintenance import manage_check_partitions
from tests.factories import make_membership, make_monitor, make_org, make_project, make_user


@pytest.mark.db
def test_ac_29_1_per_project_regression_thresholds_api_and_evaluation(
    pg_client: TestClient,
    db_session: Session,
) -> None:
    password = "StrongPassphrase#2026"
    owner = make_user(
        db_session, email=f"thresh-own-{uuid4().hex[:6]}@example.com", password=password
    )
    member = make_user(
        db_session, email=f"thresh-mem-{uuid4().hex[:6]}@example.com", password=password
    )
    org = make_org(db_session, owner=owner, name="Threshold Org")
    make_membership(db_session, org=org, user=member, role=MembershipRole.MEMBER)
    proj = make_project(db_session, org=org, name="Latency Sensitive API")
    mon = make_monitor(db_session, project=proj, name="Gateway", url="https://example.com/gw")
    manage_check_partitions(db_session)
    db_session.flush()

    # 1. Non-admin member cannot update regression thresholds (403).
    mem_login = pg_client.post(
        "/api/v1/auth/login",
        json={"email": member.email, "password": password},
        headers={"Origin": "http://localhost:3000"},
    )
    assert mem_login.status_code == 200
    mem_headers = {
        "X-CSRF-Token": pg_client.cookies.get("sw_csrf") or "",
        "Origin": "http://localhost:3000",
    }
    forbidden_resp = pg_client.patch(
        f"/api/v1/projects/{proj.id}",
        json={"regression_thresholds": {"p95_ratio": 1.15}},
        headers=mem_headers,
    )
    assert forbidden_resp.status_code == 403

    # 2. Owner logs in; invalid threshold fails with 422.
    own_login = pg_client.post(
        "/api/v1/auth/login",
        json={"email": owner.email, "password": password},
        headers={"Origin": "http://localhost:3000"},
    )
    assert own_login.status_code == 200
    own_headers = {
        "X-CSRF-Token": pg_client.cookies.get("sw_csrf") or "",
        "Origin": "http://localhost:3000",
    }
    bad_resp = pg_client.patch(
        f"/api/v1/projects/{proj.id}",
        json={"regression_thresholds": {"p95_ratio": 0.9}},
        headers=own_headers,
    )
    assert bad_resp.status_code == 422

    # 3. Owner tightens p95 thresholds (1.15x / 30ms).
    patch_resp = pg_client.patch(
        f"/api/v1/projects/{proj.id}",
        json={"regression_thresholds": {"p95_ratio": 1.15, "p95_min_diff_ms": 30}},
        headers=own_headers,
    )
    assert patch_resp.status_code == 200
    rt = patch_resp.json()["data"]["regression_thresholds"]
    assert rt["is_custom"] is True
    assert rt["p95_ratio"] == 1.15
    assert rt["p95_min_diff_ms"] == 30

    # 4. Seed deployment + check history: before p95=200ms, after p95=240ms (+20%, +40ms).
    deploy_time = utcnow() - timedelta(minutes=70)
    dep = Deployment(
        organization_id=org.id,
        project_id=proj.id,
        external_id=f"rel-{uuid4().hex[:8]}",
        source=DeploymentSource.API,
        environment="production",
        status=DeploymentStatus.SUCCESS,
        commit_sha="a" * 40,
        ref="main",
        started_at=deploy_time - timedelta(minutes=2),
        finished_at=deploy_time,
    )
    db_session.add(dep)
    db_session.flush()

    for i in range(25):
        ts_before = deploy_time - timedelta(minutes=30 + i)
        db_session.add(
            CheckResult(
                checked_at=ts_before,
                monitor_id=mon.id,
                organization_id=org.id,
                scheduled_at=ts_before,
                region="us-east",
                attempt=1,
                success=True,
                status_code=200,
                response_time_ms=200,
            )
        )
        ts_after = deploy_time + timedelta(minutes=1 + i)
        db_session.add(
            CheckResult(
                checked_at=ts_after,
                monitor_id=mon.id,
                organization_id=org.id,
                scheduled_at=ts_after,
                region="us-east",
                attempt=1,
                success=True,
                status_code=200,
                response_time_ms=240,
            )
        )
    db_session.flush()

    comparisons = evaluate_deployment(
        db_session,
        deployment_id=UUID(str(dep.id)),
        phase=ComparisonPhase.FINAL,
    )
    assert len(comparisons) == 1
    assert comparisons[0].verdict == ComparisonVerdict.REGRESSED
    assert any(r["rule"] == "R2_p95_latency" for r in comparisons[0].reasons)

    # Confirm performance_regression incident opened for this deployment.
    inc_resp = pg_client.get(f"/api/v1/projects/{proj.id}/incidents")
    assert inc_resp.status_code == 200
    assert any(i["type"] == "performance_regression" for i in inc_resp.json()["data"])

    # 5. Reset thresholds to defaults -> re-evaluating yields UNCHANGED.
    reset_resp = pg_client.patch(
        f"/api/v1/projects/{proj.id}",
        json={"regression_thresholds": None},
        headers=own_headers,
    )
    assert reset_resp.status_code == 200
    reset_rt = reset_resp.json()["data"]["regression_thresholds"]
    assert reset_rt["is_custom"] is False
    assert reset_rt["p95_ratio"] == 1.3
    assert reset_rt["p95_min_diff_ms"] == 100

    comparisons_default = evaluate_deployment(
        db_session,
        deployment_id=UUID(str(dep.id)),
        phase=ComparisonPhase.FINAL,
    )
    assert comparisons_default[0].verdict == ComparisonVerdict.UNCHANGED
