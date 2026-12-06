"""PostgreSQL-backed integration tests for Phase 5 (GitHub webhooks, deploy ingest, incidents)."""

from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.deployments.enums import DeploymentStatus
from app.modules.deployments.models import Deployment
from app.modules.deployments.service import process_webhook_deployment_event
from app.modules.incidents.enums import IncidentType
from app.modules.incidents.models import Incident
from app.modules.projects.enums import DeploymentSourceMode
from tests.factories import (
    make_deploy_token,
    make_github_installation,
    make_org,
    make_project,
    make_repository,
    make_user,
)

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "github"


@pytest.mark.db
def test_ac_11_2_deploy_token_ingest_idempotent_and_failure_incident(
    pg_client: TestClient, db_session: Session
) -> None:
    owner = make_user(db_session)
    org = make_org(db_session, owner=owner)
    project = make_project(db_session, org=org, created_by=owner)
    _tok, raw_token = make_deploy_token(db_session, project=project, created_by=owner)

    # Invalid deploy token rejected with 401
    bad = pg_client.post(
        "/api/v1/ingest/deployments",
        json={"external_id": "run-1", "environment": "production", "status": "success"},
        headers={"Authorization": "Bearer swd_invalid1_bogus"},
    )
    assert bad.status_code == 401

    # First valid ingest returns 201
    first = pg_client.post(
        "/api/v1/ingest/deployments",
        json={
            "external_id": "run-42",
            "environment": "production",
            "status": "failure",
            "commit_sha": "3f9a1c2b7d4e5f60718293a4b5c6d7e8f9012345",
            "commit_message": "Broken release",
        },
        headers={"Authorization": f"Bearer {raw_token}"},
    )
    assert first.status_code == 201
    dep_id = first.json()["data"]["id"]

    # Deployment failure opened a deployment_failed incident
    inc = db_session.scalar(select(Incident).where(Incident.deployment_id == dep_id))
    assert inc is not None
    assert inc.type == IncidentType.DEPLOYMENT_FAILED

    # Same external_id updates idempotently (returns 200) and resolves incident when success
    second = pg_client.post(
        "/api/v1/ingest/deployments",
        json={
            "external_id": "run-42",
            "environment": "production",
            "status": "success",
        },
        headers={"Authorization": f"Bearer {raw_token}"},
    )
    assert second.status_code == 200
    assert second.json()["data"]["status"] == DeploymentStatus.SUCCESS.value


@pytest.mark.db
def test_ac_11_1_webhook_signature_dedup_and_deployment_creation(
    pg_client: TestClient, db_session: Session
) -> None:
    owner = make_user(db_session)
    org = make_org(db_session, owner=owner)
    inst = make_github_installation(
        db_session, org=org, installed_by=owner, github_installation_id=777001
    )
    repo = make_repository(db_session, org=org, core_installation=inst, github_repo_id=9001001)
    proj = make_project(db_session, org=org, created_by=owner)
    proj.repository_id = repo.id
    proj.deployment_source = DeploymentSourceMode.GITHUB_DEPLOYMENTS
    db_session.flush()

    raw_bytes = (FIXTURES_DIR / "deployment_status_success.json").read_bytes()
    secret = get_settings().github_webhook_secret.get_secret_value() or "change-me"
    sig = "sha256=" + hmac.new(secret.encode("utf-8"), raw_bytes, hashlib.sha256).hexdigest()

    bad_sig = pg_client.post(
        "/api/v1/webhooks/github",
        content=raw_bytes,
        headers={
            "X-Hub-Signature-256": "sha256=" + "0" * 64,
            "X-GitHub-Delivery": "deliv-1",
            "X-GitHub-Event": "deployment_status",
            "Content-Type": "application/json",
        },
    )
    assert bad_sig.status_code == 401

    ok = pg_client.post(
        "/api/v1/webhooks/github",
        content=raw_bytes,
        headers={
            "X-Hub-Signature-256": sig,
            "X-GitHub-Delivery": "deliv-2",
            "X-GitHub-Event": "deployment_status",
            "Content-Type": "application/json",
        },
    )
    assert ok.status_code == 202
    assert ok.json()["data"]["duplicate"] is False

    # Duplicate delivery returns 202 duplicate=True
    dup = pg_client.post(
        "/api/v1/webhooks/github",
        content=raw_bytes,
        headers={
            "X-Hub-Signature-256": sig,
            "X-GitHub-Delivery": "deliv-2",
            "X-GitHub-Event": "deployment_status",
            "Content-Type": "application/json",
        },
    )
    assert dup.status_code == 202
    assert dup.json()["data"]["duplicate"] is True

    outcome = process_webhook_deployment_event(db_session, "deliv-2")
    assert outcome == "processed"
    dep = db_session.scalar(select(Deployment).where(Deployment.project_id == proj.id))
    assert dep is not None
    assert dep.external_id == "550011"
    assert dep.status == DeploymentStatus.SUCCESS
    assert json.loads(raw_bytes.decode("utf-8"))["repository"]["id"] == 9001001
