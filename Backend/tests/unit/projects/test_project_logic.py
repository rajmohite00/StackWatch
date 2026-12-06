"""Unit tests for project schemas, slug validation, and summary helpers."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.modules.projects.models import Project
from app.modules.projects.schemas import DeployTokenCreate, ProjectCreate, ProjectUpdate
from app.modules.projects.service import get_summary, to_project_read


def test_project_create_and_update_schemas() -> None:
    payload = ProjectCreate(
        name="Shop API",
        slug="  Shop-API ",
        production_url="https://api.shop.example.com",
        environment="production",
    )
    assert payload.slug == "shop-api"

    with pytest.raises(ValidationError):
        ProjectCreate(name="Bad", slug="-invalid")

    upd = ProjectUpdate(ai_enabled=False)
    assert upd.ai_enabled is False

    tok = DeployTokenCreate(name="CI deploy")
    assert tok.name == "CI deploy"


def test_to_project_read_and_empty_summary() -> None:
    now = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
    proj = Project(
        id=uuid4(),
        organization_id=uuid4(),
        name="Shop",
        slug="shop",
        description=None,
        production_url="https://shop.example.com",
        environment="production",
        ai_enabled=True,
        created_at=now,
        updated_at=now,
    )
    read = to_project_read(proj)
    assert read.slug == "shop"
    assert read.deployment_source.value == "api_only"
    assert read.repository is None

    summary = get_summary(None, proj, tz="UTC")  # type: ignore[arg-type]
    assert summary.status == "unknown"
    assert summary.open_incident_count == 0
    assert summary.uptime.h24 is None
