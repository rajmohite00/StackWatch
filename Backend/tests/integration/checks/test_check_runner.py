"""Integration tests for monitor dispatching, SKIP LOCKED, and partition management."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.checks import service as checks_service
from app.modules.monitors.enums import MonitorStatus
from app.workers.maintenance import manage_check_partitions
from tests.factories import make_monitor, make_org, make_project, make_user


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
