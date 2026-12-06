"""Test clock helper for deterministic UTC timestamps without external dependencies."""

from __future__ import annotations

from datetime import datetime, timedelta

from pytest import MonkeyPatch

from app.core import time as core_time


class FrozenClock:
    """Controllable UTC clock patching app.core.time.utcnow."""

    def __init__(self, initial: datetime, monkeypatch: MonkeyPatch) -> None:
        self.now = initial
        monkeypatch.setattr(core_time, "utcnow", lambda: self.now)

    def advance(self, **kwargs: float) -> datetime:
        self.now = self.now + timedelta(**kwargs)
        return self.now
