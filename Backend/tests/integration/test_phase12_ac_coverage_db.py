"""PostgreSQL-backed integration tests covering AC-03.1, AC-03.2, and AC-04.1."""

from __future__ import annotations

import hashlib
import hmac
import json
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.audit.models import AuditLog
from app.modules.deployments.models import Deployment
from app.modules.deployments.service import process_webhook_deployment_event
from app.modules.github.enums import GithubAppKind
from app.modules.github.service import (
    complete_oauth_callback,
    encode_oauth_state,
    process_webhook_delivery,
)
from tests.factories import (
    make_github_installation,
    make_org,
    make_project,
    make_repository,
    make_user,
)


def _sign_github(raw_body: bytes, secret: str) -> str:
    digest = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


@pytest.mark.db
def test_ac_03_1_forged_installation_callback_rejected_and_audited(
    db_session: Session,
) -> None:
    owner = make_user(db_session, email=f"gh-ac031-{uuid4().hex[:6]}@example.com")
    org = make_org(db_session, owner=owner, name="GitHub Callback Org")
    nonce = f"nonce-{uuid4().hex[:8]}"
    state = encode_oauth_state(
        organization_id=org.id,
        user_id=owner.id,
        app_kind=GithubAppKind.CORE,
        nonce=nonce,
    )
    fake_redis = MagicMock()
    fake_redis.delete.return_value = 1

    with (
        patch(
            "app.modules.github.client.GitHubClient.exchange_oauth_code",
            return_value="gho_valid_user_token",
        ),
        patch(
            "app.modules.github.client.GitHubClient.list_user_installations",
            return_value=[111111],
        ),
    ):
        redirect_url = complete_oauth_callback(
            db_session,
            user=owner,
            redis_client=fake_redis,
            code="oauth-code-123",
            installation_id=999999,
            setup_action="install",
            state=state,
        )

    assert "github_error=installation_not_accessible" in redirect_url
    audit = db_session.scalar(
        select(AuditLog).where(
            AuditLog.organization_id == org.id,
            AuditLog.action == "github.installation_link_rejected",
        )
    )
    assert audit is not None
    assert audit.target_id == "999999"


@pytest.mark.db
def test_ac_03_2_uninstall_webhook_marks_removed_and_stops_deployment_ingestion(
    pg_client: TestClient,
    db_session: Session,
) -> None:
    password = "StrongPassphrase#2026"
    owner = make_user(
        db_session, email=f"gh-ac032-{uuid4().hex[:6]}@example.com", password=password
    )
    org = make_org(db_session, owner=owner, name="Uninstall Org")
    ext_install_id = 888001 + int(uuid4().int % 100000)
    inst = make_github_installation(
        db_session,
        org=org,
        installed_by=owner,
        app_kind=GithubAppKind.CORE,
        github_installation_id=ext_install_id,
    )
    repo = make_repository(
        db_session,
        org=org,
        core_installation=inst,
        github_repo_id=990001 + int(uuid4().int % 100000),
        full_name="acme/uninstalled-app",
    )
    proj = make_project(db_session, org=org, name="Uninstall Service")
    proj.repository_id = repo.id
    db_session.flush()

    settings = get_settings()
    orig_secret = settings.github_webhook_secret
    settings.github_webhook_secret = SecretStr("gh_webhook_ac032_secret")
    try:
        # 1. Deliver signed installation deleted webhook
        deliv_uninstall = f"deliv-uninstall-{uuid4().hex[:8]}"
        uninstall_body = json.dumps(
            {
                "action": "deleted",
                "installation": {"id": ext_install_id},
            }
        ).encode()
        resp = pg_client.post(
            "/api/v1/webhooks/github",
            content=uninstall_body,
            headers={
                "X-GitHub-Delivery": deliv_uninstall,
                "X-GitHub-Event": "installation",
                "X-Hub-Signature-256": _sign_github(uninstall_body, "gh_webhook_ac032_secret"),
            },
        )
        assert resp.status_code == 202

        outcome = process_webhook_delivery(db_session, deliv_uninstall)
        assert outcome == "processed"
        db_session.refresh(inst)
        assert inst.removed_at is not None

        # Removed installations are excluded from active installations and mark repo removed
        login_resp = pg_client.post(
            "/api/v1/auth/login",
            json={"email": owner.email, "password": password},
            headers={"Origin": "http://localhost:3000"},
        )
        assert login_resp.status_code == 200
        insts_resp = pg_client.get(f"/api/v1/organizations/{org.id}/github/installations")
        assert insts_resp.status_code == 200
        assert all(i["id"] != str(inst.id) for i in insts_resp.json()["data"])
        db_session.refresh(repo)
        assert repo.removed_at is not None

        # 2. Subsequent deployment webhook for removed installation is ignored
        deliv_deploy = f"deliv-dep-{uuid4().hex[:8]}"
        deploy_body = json.dumps(
            {
                "action": "created",
                "installation": {"id": ext_install_id},
                "repository": {"id": repo.github_repo_id, "full_name": repo.full_name},
                "deployment": {
                    "id": 777123,
                    "environment": "production",
                    "sha": "b" * 40,
                    "ref": "main",
                },
            }
        ).encode()
        dep_resp = pg_client.post(
            "/api/v1/webhooks/github",
            content=deploy_body,
            headers={
                "X-GitHub-Delivery": deliv_deploy,
                "X-GitHub-Event": "deployment",
                "X-Hub-Signature-256": _sign_github(deploy_body, "gh_webhook_ac032_secret"),
            },
        )
        assert dep_resp.status_code == 202
        dep_outcome = process_webhook_deployment_event(db_session, deliv_deploy)
        assert dep_outcome == "ignored"
        created_deps = db_session.scalars(
            select(Deployment).where(Deployment.project_id == proj.id)
        ).all()
        assert created_deps == []
    finally:
        settings.github_webhook_secret = orig_secret


@pytest.mark.db
def test_ac_04_1_connect_foreign_repository_returns_404(
    pg_client: TestClient,
    db_session: Session,
) -> None:
    password = "StrongPassphrase#2026"
    owner_a = make_user(
        db_session, email=f"repo-a-{uuid4().hex[:6]}@example.com", password=password
    )
    owner_b = make_user(
        db_session, email=f"repo-b-{uuid4().hex[:6]}@example.com", password=password
    )
    org_a = make_org(db_session, owner=owner_a, name="Org A")
    org_b = make_org(db_session, owner=owner_b, name="Org B")

    inst_a = make_github_installation(
        db_session,
        org=org_a,
        installed_by=owner_a,
        github_installation_id=777123 + int(uuid4().int % 100000),
    )
    repo_a = make_repository(
        db_session,
        org=org_a,
        core_installation=inst_a,
        github_repo_id=666456 + int(uuid4().int % 100000),
        full_name="org-a/secret-service",
    )
    proj_b = make_project(db_session, org=org_b, name="Org B Project")
    db_session.flush()

    login_b = pg_client.post(
        "/api/v1/auth/login",
        json={"email": owner_b.email, "password": password},
        headers={"Origin": "http://localhost:3000"},
    )
    assert login_b.status_code == 200
    headers_b = {
        "X-CSRF-Token": pg_client.cookies.get("sw_csrf") or "",
        "Origin": "http://localhost:3000",
    }

    resp = pg_client.put(
        f"/api/v1/projects/{proj_b.id}/repository",
        json={
            "repository_id": str(repo_a.id),
            "deployment_source": "github_deployments",
        },
        headers=headers_b,
    )
    assert resp.status_code == 404
