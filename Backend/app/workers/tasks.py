"""Central task registry imported by Celery for autodiscovery."""

from __future__ import annotations

from app.workers import maintenance  # noqa: F401
