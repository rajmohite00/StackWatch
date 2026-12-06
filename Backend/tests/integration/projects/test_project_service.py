"""Integration tests for project limits, deploy tokens, and soft deletion."""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from app.core.errors import BlockedTargetError, LimitReachedError
from app.core.security import hash_token
from app.modules.projects import service as project_service
from app.modules.projects.schemas import ProjectCreate
from tests.factories import make_org, make_user


@pytest.mark.db
def test_project_limits_and_ssrf_url_validation(db_session: Session) -> None:
    owner = make_user(db_session, email="projowner@example.com")
    org = make_org(db_session, owner=owner, limits={"projects_per_organization": 1})

    with pytest.raises(BlockedTargetError):
        project_service.create_project(
            db_session,
            org,
            owner,
            ProjectCreate(name="Bad", production_url="http://169.254.169.254/latest"),
        )

    p1 = project_service.create_project(
        db_session,
        org,
        owner,
        ProjectCreate(name="First Project", production_url="https://example.com"),
    )
    assert p1.slug == "first-project"

    with pytest.raises(LimitReachedError):
        project_service.create_project(
            db_session,
            org,
            owner,
            ProjectCreate(name="Second Project"),
        )


@pytest.mark.db
def test_deploy_token_hash_and_revoke(db_session: Session) -> None:
    owner = make_user(db_session, email="tokowner@example.com")
    org = make_org(db_session, owner=owner)
    proj = project_service.create_project(db_session, org, owner, ProjectCreate(name="Deploy App"))

    model, plaintext = project_service.create_deploy_token(
        db_session, proj, owner, name="GitHub Actions"
    )
    assert plaintext.startswith(f"swd_{model.token_prefix}_")
    assert model.token_hash == hash_token(plaintext)

    project_service.revoke_deploy_token(db_session, proj, model.id, owner)
    assert model.revoked_at is not None
