"""Unit tests for maintenance window schemas and helper serialization."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.modules.projects.models import MaintenanceWindow
from app.modules.projects.schemas import MaintenanceWindowCreate
from app.modules.projects.service import to_maintenance_window_read


def test_maintenance_window_create_validates_time_range_and_title() -> None:
    now = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    payload = MaintenanceWindowCreate(
        title="  Primary DB upgrade  ",
        reason="  Minor patch  ",
        starts_at=now,
        ends_at=now + timedelta(hours=1),
        monitor_ids=None,
    )
    assert payload.title == "Primary DB upgrade"
    assert payload.reason == "  Minor patch  "

    with pytest.raises(ValidationError):
        MaintenanceWindowCreate(
            title="Invalid equal bounds",
            starts_at=now,
            ends_at=now,
        )

    with pytest.raises(ValidationError):
        MaintenanceWindowCreate(
            title="Invalid inverted bounds",
            starts_at=now,
            ends_at=now - timedelta(minutes=5),
        )

    with pytest.raises(ValidationError):
        MaintenanceWindowCreate(
            title="   ",
            starts_at=now,
            ends_at=now + timedelta(minutes=30),
        )


def test_to_maintenance_window_read_active_boundaries() -> None:
    start = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    end = datetime(2026, 12, 7, 13, 0, tzinfo=UTC)
    window = MaintenanceWindow(
        id=uuid4(),
        organization_id=uuid4(),
        project_id=uuid4(),
        created_by_user_id=uuid4(),
        title="Deploy window",
        reason="Release",
        starts_at=start,
        ends_at=end,
        monitor_ids=[],
        created_at=start - timedelta(hours=1),
    )

    assert to_maintenance_window_read(window, now=start - timedelta(seconds=1)).active is False
    assert to_maintenance_window_read(window, now=start).active is True
    assert to_maintenance_window_read(window, now=start + timedelta(minutes=30)).active is True
    assert to_maintenance_window_read(window, now=end).active is False
