"""Tenant isolation suite: verifies every org/resource route returns 404 to foreign users."""

from __future__ import annotations

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.main import create_app
from tests.factories import (
    make_deploy_token,
    make_deployment,
    make_github_installation,
    make_incident,
    make_invitation,
    make_monitor,
    make_notification_channel,
    make_org,
    make_project,
    make_repository,
    make_session,
    make_user,
)

# Every route accepting org/member/invitation/project/monitor path params must be registered here.
COVERED_TENANT_ROUTES: set[tuple[str, str]] = {
    ("GET", "/api/v1/organizations/{org_id}"),
    ("PATCH", "/api/v1/organizations/{org_id}"),
    ("DELETE", "/api/v1/organizations/{org_id}"),
    ("GET", "/api/v1/organizations/{org_id}/overview"),
    ("GET", "/api/v1/organizations/{org_id}/members"),
    ("PATCH", "/api/v1/organizations/{org_id}/members/{membership_id}"),
    ("DELETE", "/api/v1/organizations/{org_id}/members/{membership_id}"),
    ("POST", "/api/v1/organizations/{org_id}/transfer-ownership"),
    ("GET", "/api/v1/organizations/{org_id}/invitations"),
    ("POST", "/api/v1/organizations/{org_id}/invitations"),
    ("DELETE", "/api/v1/invitations/{invitation_id}"),
    ("GET", "/api/v1/organizations/{org_id}/projects"),
    ("POST", "/api/v1/organizations/{org_id}/projects"),
    ("GET", "/api/v1/projects/{project_id}"),
    ("PATCH", "/api/v1/projects/{project_id}"),
    ("DELETE", "/api/v1/projects/{project_id}"),
    ("GET", "/api/v1/projects/{project_id}/summary"),
    ("GET", "/api/v1/projects/{project_id}/deploy-tokens"),
    ("POST", "/api/v1/projects/{project_id}/deploy-tokens"),
    ("DELETE", "/api/v1/projects/{project_id}/deploy-tokens/{token_id}"),
    ("GET", "/api/v1/projects/{project_id}/monitors"),
    ("POST", "/api/v1/projects/{project_id}/monitors"),
    ("POST", "/api/v1/projects/{project_id}/monitors/discover"),
    ("POST", "/api/v1/projects/{project_id}/monitors/bulk"),
    ("POST", "/api/v1/projects/{project_id}/monitors/test"),
    ("GET", "/api/v1/monitors/{monitor_id}"),
    ("PATCH", "/api/v1/monitors/{monitor_id}"),
    ("DELETE", "/api/v1/monitors/{monitor_id}"),
    ("POST", "/api/v1/monitors/{monitor_id}/pause"),
    ("POST", "/api/v1/monitors/{monitor_id}/resume"),
    ("GET", "/api/v1/monitors/{monitor_id}/checks"),
    ("GET", "/api/v1/monitors/{monitor_id}/metrics"),
    ("GET", "/api/v1/monitors/{monitor_id}/ssl"),
    ("GET", "/api/v1/monitors/{monitor_id}/baseline"),
    ("GET", "/api/v1/organizations/{org_id}/incidents"),
    ("GET", "/api/v1/projects/{project_id}/incidents"),
    ("GET", "/api/v1/incidents/{incident_id}"),
    ("PATCH", "/api/v1/incidents/{incident_id}"),
    ("GET", "/api/v1/incidents/{incident_id}/events"),
    ("POST", "/api/v1/incidents/{incident_id}/notes"),
    ("GET", "/api/v1/organizations/{org_id}/notification-channels"),
    ("POST", "/api/v1/organizations/{org_id}/notification-channels"),
    ("PATCH", "/api/v1/notification-channels/{channel_id}"),
    ("DELETE", "/api/v1/notification-channels/{channel_id}"),
    ("POST", "/api/v1/notification-channels/{channel_id}/test"),
    ("GET", "/api/v1/organizations/{org_id}/notification-deliveries"),
    ("GET", "/api/v1/organizations/{org_id}/github/installations"),
    ("POST", "/api/v1/github/installations/{installation_id}/sync"),
    ("GET", "/api/v1/github/installations/{installation_id}/repositories"),
    ("PUT", "/api/v1/projects/{project_id}/repository"),
    ("DELETE", "/api/v1/projects/{project_id}/repository"),
    ("GET", "/api/v1/projects/{project_id}/deployments"),
    ("GET", "/api/v1/deployments/{deployment_id}"),
    ("GET", "/api/v1/deployments/{deployment_id}/comparisons"),
}


def test_all_tenant_routes_are_covered_by_isolation_suite() -> None:
    app = create_app(
        Settings(
            app_env="development",
            secret_key="isolation-check-secret",
            llm_provider="fake",
        )
    )
    tenant_routes: set[tuple[str, str]] = set()
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        if any(
            param in route.path
            for param in (
                "{org_id}",
                "{membership_id}",
                "{invitation_id}",
                "{project_id}",
                "{monitor_id}",
                "{incident_id}",
                "{channel_id}",
                "{installation_id}",
                "{deployment_id}",
            )
        ):
            for method in route.methods:
                if method not in ("HEAD", "OPTIONS"):
                    tenant_routes.add((method, route.path))

    uncovered = tenant_routes - COVERED_TENANT_ROUTES
    assert not uncovered, f"Uncovered tenant routes: {sorted(uncovered)}"


@pytest.mark.db
def test_ac_24_1_foreign_org_resources_return_404(
    pg_client: TestClient, db_session: Session
) -> None:
    owner_a = make_user(db_session, email="ownera@example.com")
    org_a = make_org(db_session, owner=owner_a, name="Org A", slug="org-a")
    inv_a, _ = make_invitation(
        db_session, org=org_a, email="someone@example.com", invited_by=owner_a
    )

    user_b = make_user(db_session, email="userb@example.com")
    make_org(db_session, owner=user_b, name="Org B", slug="org-b")
    _, token_b = make_session(db_session, user=user_b)

    pg_client.cookies.set("sw_session", token_b)
    pg_client.cookies.set("sw_csrf", "csrf-b")
    headers = {"X-CSRF-Token": "csrf-b", "Origin": "http://localhost:3000"}

    # Membership ID in Org A
    from sqlalchemy import select

    from app.modules.organizations.models import Membership

    mem_a = db_session.scalar(select(Membership).where(Membership.organization_id == org_a.id))
    assert mem_a is not None

    assert pg_client.get(f"/api/v1/organizations/{org_a.id}").status_code == 404
    assert (
        pg_client.patch(
            f"/api/v1/organizations/{org_a.id}", json={"name": "Hacked"}, headers=headers
        ).status_code
        == 404
    )
    assert (
        pg_client.request(
            "DELETE",
            f"/api/v1/organizations/{org_a.id}",
            json={"confirm_slug": org_a.slug},
            headers=headers,
        ).status_code
        == 404
    )
    assert pg_client.get(f"/api/v1/organizations/{org_a.id}/members").status_code == 404
    assert (
        pg_client.patch(
            f"/api/v1/organizations/{org_a.id}/members/{mem_a.id}",
            json={"role": "viewer"},
            headers=headers,
        ).status_code
        == 404
    )
    assert (
        pg_client.delete(
            f"/api/v1/organizations/{org_a.id}/members/{mem_a.id}", headers=headers
        ).status_code
        == 404
    )
    assert (
        pg_client.post(
            f"/api/v1/organizations/{org_a.id}/transfer-ownership",
            json={"membership_id": str(mem_a.id)},
            headers=headers,
        ).status_code
        == 404
    )
    assert pg_client.get(f"/api/v1/organizations/{org_a.id}/invitations").status_code == 404
    assert (
        pg_client.post(
            f"/api/v1/organizations/{org_a.id}/invitations",
            json={"email": "x@example.com", "role": "viewer"},
            headers=headers,
        ).status_code
        == 404
    )
    assert pg_client.delete(f"/api/v1/invitations/{inv_a.id}", headers=headers).status_code == 404

    proj_a = make_project(db_session, org=org_a)
    tok_a, _ = make_deploy_token(db_session, project=proj_a, created_by=owner_a)

    assert pg_client.get(f"/api/v1/organizations/{org_a.id}/overview").status_code == 404
    assert pg_client.get(f"/api/v1/organizations/{org_a.id}/projects").status_code == 404
    assert (
        pg_client.post(
            f"/api/v1/organizations/{org_a.id}/projects",
            json={"name": "Foreign"},
            headers=headers,
        ).status_code
        == 404
    )
    assert pg_client.get(f"/api/v1/projects/{proj_a.id}").status_code == 404
    assert (
        pg_client.patch(
            f"/api/v1/projects/{proj_a.id}",
            json={"name": "Hacked"},
            headers=headers,
        ).status_code
        == 404
    )
    assert pg_client.delete(f"/api/v1/projects/{proj_a.id}", headers=headers).status_code == 404
    assert pg_client.get(f"/api/v1/projects/{proj_a.id}/summary").status_code == 404
    assert pg_client.get(f"/api/v1/projects/{proj_a.id}/deploy-tokens").status_code == 404
    assert (
        pg_client.post(
            f"/api/v1/projects/{proj_a.id}/deploy-tokens",
            json={"name": "Hacked"},
            headers=headers,
        ).status_code
        == 404
    )
    assert (
        pg_client.delete(
            f"/api/v1/projects/{proj_a.id}/deploy-tokens/{tok_a.id}",
            headers=headers,
        ).status_code
        == 404
    )

    mon_a = make_monitor(db_session, project=proj_a)
    assert pg_client.get(f"/api/v1/projects/{proj_a.id}/monitors").status_code == 404
    assert (
        pg_client.post(
            f"/api/v1/projects/{proj_a.id}/monitors",
            json={"name": "Foreign", "url": "https://example.com"},
            headers=headers,
        ).status_code
        == 404
    )
    assert (
        pg_client.post(
            f"/api/v1/projects/{proj_a.id}/monitors/test",
            json={"name": "Foreign", "url": "https://example.com"},
            headers=headers,
        ).status_code
        == 404
    )
    assert (
        pg_client.post(
            f"/api/v1/projects/{proj_a.id}/monitors/discover",
            json={"url": "https://example.com"},
            headers=headers,
        ).status_code
        == 404
    )
    assert (
        pg_client.post(
            f"/api/v1/projects/{proj_a.id}/monitors/bulk",
            json={"items": [{"name": "Foreign", "url": "https://example.com"}]},
            headers=headers,
        ).status_code
        == 404
    )
    assert pg_client.get(f"/api/v1/monitors/{mon_a.id}").status_code == 404
    assert (
        pg_client.patch(
            f"/api/v1/monitors/{mon_a.id}", json={"name": "Hacked"}, headers=headers
        ).status_code
        == 404
    )
    assert pg_client.delete(f"/api/v1/monitors/{mon_a.id}", headers=headers).status_code == 404
    assert pg_client.post(f"/api/v1/monitors/{mon_a.id}/pause", headers=headers).status_code == 404
    assert pg_client.post(f"/api/v1/monitors/{mon_a.id}/resume", headers=headers).status_code == 404
    assert pg_client.get(f"/api/v1/monitors/{mon_a.id}/checks").status_code == 404
    assert pg_client.get(f"/api/v1/monitors/{mon_a.id}/metrics").status_code == 404
    assert pg_client.get(f"/api/v1/monitors/{mon_a.id}/ssl").status_code == 404
    assert pg_client.get(f"/api/v1/monitors/{mon_a.id}/baseline").status_code == 404

    inc_a = make_incident(db_session, project=proj_a, monitor=mon_a)
    assert pg_client.get(f"/api/v1/organizations/{org_a.id}/incidents").status_code == 404
    assert pg_client.get(f"/api/v1/projects/{proj_a.id}/incidents").status_code == 404
    assert pg_client.get(f"/api/v1/incidents/{inc_a.id}").status_code == 404
    assert (
        pg_client.patch(
            f"/api/v1/incidents/{inc_a.id}", json={"status": "acknowledged"}, headers=headers
        ).status_code
        == 404
    )
    assert pg_client.get(f"/api/v1/incidents/{inc_a.id}/events").status_code == 404
    assert (
        pg_client.post(
            f"/api/v1/incidents/{inc_a.id}/notes", json={"note": "Hacked"}, headers=headers
        ).status_code
        == 404
    )

    ch_a = make_notification_channel(db_session, org=org_a, created_by=owner_a)
    assert (
        pg_client.get(f"/api/v1/organizations/{org_a.id}/notification-channels").status_code == 404
    )
    assert (
        pg_client.post(
            f"/api/v1/organizations/{org_a.id}/notification-channels",
            json={
                "type": "discord",
                "name": "Hacked",
                "events": ["incident.opened"],
                "webhook_url": "https://discord.com/api/webhooks/12345/abc",
            },
            headers=headers,
        ).status_code
        == 404
    )
    assert (
        pg_client.patch(
            f"/api/v1/notification-channels/{ch_a.id}",
            json={"name": "Hacked"},
            headers=headers,
        ).status_code
        == 404
    )
    assert (
        pg_client.delete(f"/api/v1/notification-channels/{ch_a.id}", headers=headers).status_code
        == 404
    )
    assert (
        pg_client.post(f"/api/v1/notification-channels/{ch_a.id}/test", headers=headers).status_code
        == 404
    )
    assert (
        pg_client.get(f"/api/v1/organizations/{org_a.id}/notification-deliveries").status_code
        == 404
    )

    inst_a = make_github_installation(db_session, org=org_a, installed_by=owner_a)
    repo_a = make_repository(db_session, org=org_a, core_installation=inst_a)
    dep_a = make_deployment(db_session, project=proj_a, repository=repo_a)
    assert (
        pg_client.get(f"/api/v1/organizations/{org_a.id}/github/installations").status_code == 404
    )
    assert (
        pg_client.post(
            f"/api/v1/github/installations/{inst_a.id}/sync", headers=headers
        ).status_code
        == 404
    )
    assert (
        pg_client.get(f"/api/v1/github/installations/{inst_a.id}/repositories").status_code == 404
    )
    assert (
        pg_client.put(
            f"/api/v1/projects/{proj_a.id}/repository",
            json={"repository_id": str(repo_a.id), "deployment_source": "github_deployments"},
            headers=headers,
        ).status_code
        == 404
    )
    assert (
        pg_client.delete(f"/api/v1/projects/{proj_a.id}/repository", headers=headers).status_code
        == 404
    )
    assert pg_client.get(f"/api/v1/projects/{proj_a.id}/deployments").status_code == 404
    assert pg_client.get(f"/api/v1/deployments/{dep_a.id}").status_code == 404
    assert pg_client.get(f"/api/v1/deployments/{dep_a.id}/comparisons").status_code == 404
