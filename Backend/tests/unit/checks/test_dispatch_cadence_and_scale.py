"""Unit tests for scheduled check cadence (AC-06.2) and 1,000-monitor dispatch scale (AC-10.1)."""

from __future__ import annotations

import itertools
import time
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.modules.checks.service import dispatch_due_checks


def test_ac_06_2_monitor_60s_interval_average_cadence() -> None:
    start = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    scheduled_at = start
    check_times: list[datetime] = []
    mon_id = uuid4()

    for tick in range(20):
        now = start + timedelta(seconds=tick * 60 + (tick % 3))
        db = MagicMock()
        row = (mon_id, scheduled_at, 60, ["us-east"])
        db.execute.side_effect = [MagicMock(all=lambda r=row: [r]), MagicMock()]
        dispatched: list[tuple[str, list[object], str]] = []

        def _capture(
            name: str,
            *,
            args: list[object],
            queue: str,
            bucket: list[tuple[str, list[object], str]] = dispatched,
        ) -> None:
            bucket.append((name, args, queue))

        with (
            patch("app.modules.checks.service.utcnow", return_value=now),
            patch("app.modules.checks.service.celery_app.send_task", side_effect=_capture),
        ):
            count = dispatch_due_checks(db)

        assert count == 1
        recorded_ts = datetime.fromisoformat(str(dispatched[0][1][1]))
        check_times.append(recorded_ts)
        # Advance per dispatcher rule: next_due = scheduled_at + 60s
        next_due = scheduled_at + timedelta(seconds=60)
        if next_due <= now:
            next_due = now + timedelta(seconds=60)
        scheduled_at = next_due

    gaps = [(b - a).total_seconds() for a, b in itertools.pairwise(check_times)]
    avg_gap = sum(gaps) / len(gaps)
    assert 50.0 <= avg_gap <= 70.0


def test_ac_10_1_dispatch_1000_active_monitors_within_30s() -> None:
    now = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    batch_1 = [(uuid4(), now - timedelta(seconds=2), 60, ["us-east"]) for _ in range(500)]
    batch_2 = [(uuid4(), now - timedelta(seconds=2), 60, ["us-east"]) for _ in range(500)]

    select_calls = 0

    def _execute_side_effect(*_args: object, **_kwargs: object) -> MagicMock:
        nonlocal select_calls
        stmt_str = str(_args[0]) if _args else ""
        if "FROM monitors" in stmt_str:
            select_calls += 1
            if select_calls == 1:
                return MagicMock(all=lambda: batch_1)
            if select_calls == 2:
                return MagicMock(all=lambda: batch_2)
            return MagicMock(all=lambda: [])
        return MagicMock()

    db = MagicMock()
    db.execute.side_effect = _execute_side_effect

    enqueued: list[tuple[str, list[object], str]] = []
    started = time.perf_counter()
    with (
        patch("app.modules.checks.service.utcnow", return_value=now),
        patch(
            "app.modules.checks.service.celery_app.send_task",
            side_effect=lambda name, *, args, queue: enqueued.append((name, args, queue)),
        ),
    ):
        dispatched = dispatch_due_checks(db)
    elapsed = time.perf_counter() - started

    assert dispatched == 1000
    assert len(enqueued) == 1000
    assert elapsed < 30.0
