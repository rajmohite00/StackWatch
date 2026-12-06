"""Unit tests for deploy token parsing, ingest payload validation, and project matching."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.modules.deployments.enums import DeploymentStatus
from app.modules.deployments.schemas import DeploymentIngestRequest
from app.modules.deployments.service import (
    parse_deploy_token_prefix,
    project_matches_deployment_event,
)
from app.modules.github.models import Repository
from app.modules.github.webhooks import MappedDeploymentEvent
from app.modules.projects.enums import DeploymentSourceMode
from app.modules.projects.models import Project


def test_parse_deploy_token_prefix() -> None:
    assert parse_deploy_token_prefix("swd_abcd1234_secretvalue999") == "abcd1234"
    assert parse_deploy_token_prefix("swd_short_secret") is None
    assert parse_deploy_token_prefix("Bearer swd_abcd1234_secret") is None
    assert parse_deploy_token_prefix("swd_abcd1234_") is None


def test_deployment_ingest_request_validation() -> None:
    now = datetime(2026, 12, 6, 14, 0, tzinfo=UTC)
    req = DeploymentIngestRequest(
        external_id="run-123",
        environment="production",
        status=DeploymentStatus.SUCCESS,
        commit_sha="3F9A1C2B7D4E5F60718293A4B5C6D7E8F9012345",
        url="https://github.com/acme/shop/actions/runs/123",
        started_at=now,
        finished_at=now + timedelta(minutes=2),
    )
    assert req.commit_sha == "3f9a1c2b7d4e5f60718293a4b5c6d7e8f9012345"

    with pytest.raises(ValidationError):
        DeploymentIngestRequest(
            external_id="run-123",
            status=DeploymentStatus.SUCCESS,
            commit_sha="not-hex-sha",
        )

    with pytest.raises(ValidationError):
        DeploymentIngestRequest(
            external_id="run-123",
            status=DeploymentStatus.SUCCESS,
            url="javascript:alert(1)",
        )

    with pytest.raises(ValidationError):
        DeploymentIngestRequest(
            external_id="run-123",
            status=DeploymentStatus.SUCCESS,
            started_at=now,
            finished_at=now - timedelta(seconds=10),
        )


def test_project_matches_deployment_event_rules() -> None:
    org_id = uuid4()
    repo = Repository(
        id=uuid4(),
        organization_id=org_id,
        github_repo_id=9001001,
        full_name="acme/shop",
        default_branch="main",
        is_private=False,
        html_url="https://github.com/acme/shop",
        is_archived=False,
    )
    proj = Project(
        id=uuid4(),
        organization_id=org_id,
        name="Shop",
        slug="shop",
        environment="production",
        repository_id=repo.id,
        deployment_source=DeploymentSourceMode.WORKFLOW_RUNS,
        deployment_workflow_name="Deploy Production",
        deployment_branch="main",
    )

    now = datetime(2026, 12, 6, 14, 0, tzinfo=UTC)
    wf_ok = MappedDeploymentEvent(
        repo_github_id=9001001,
        source="workflow_run",
        external_id="1",
        environment="production",
        status="success",
        commit_sha=None,
        commit_message=None,
        commit_author=None,
        ref="main",
        html_url=None,
        started_at=now,
        finished_at=now,
        branch_name="main",
        workflow_name="Deploy Production",
    )
    assert project_matches_deployment_event(proj, repo=repo, mapped=wf_ok) is True

    wf_other = MappedDeploymentEvent(
        repo_github_id=9001001,
        source="workflow_run",
        external_id="2",
        environment="production",
        status="success",
        commit_sha=None,
        commit_message=None,
        commit_author=None,
        ref="main",
        html_url=None,
        started_at=now,
        finished_at=now,
        branch_name="main",
        workflow_name="Lint",
    )
    assert project_matches_deployment_event(proj, repo=repo, mapped=wf_other) is False
