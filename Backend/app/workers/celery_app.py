"""Celery application configuration, queues, routes, and beat schedule."""

from __future__ import annotations

import os

from celery import Celery
from celery.schedules import crontab
from kombu import Queue  # type: ignore[attr-defined]

# Use DATABASE_URL from the environment (Supabase on Render).
# Earlier this line FORCED SQLite on import, which overwrote the Supabase URL for the
# whole API too (this module is imported by the auth service before settings load).
# SQLite is only a fallback when DATABASE_URL is not set at all.
if not os.getenv("DATABASE_URL", "").strip():
    os.environ["DATABASE_URL"] = (
        "sqlite:////data/stackwatch.db"
        if os.getenv("APP_ENV") == "production"
        else "sqlite:///./stackwatch.db"
    )

from app.core.config import get_settings

settings = get_settings()

_BROKER_URL = (settings.celery_broker_url or "").strip()

# No broker configured (Render free tier without Redis): run tasks inside the API
# process instead. See app/workers/local_runner.py for why "memory://" was broken.
LOCAL_MODE = not _BROKER_URL

celery_app = Celery(
    "stackwatch",
    broker=_BROKER_URL or "memory://",
    include=["app.workers.tasks", "app.workers.maintenance"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    result_backend=None,
    task_ignore_result=True,
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_transport_options={"visibility_timeout": 3600},
    task_default_queue="default",
    task_queues=(
        Queue("checks"),
        Queue("webhooks"),
        Queue("analysis"),
        Queue("notifications"),
        Queue("default"),
    ),
    task_routes={
        "checks.dispatch_due": {"queue": "checks"},
        "checks.run_check": {"queue": "checks"},
        "checks.dispatch_ssl_due": {"queue": "checks"},
        "checks.run_ssl_check": {"queue": "checks"},
        "checks.rollup_hour": {"queue": "default"},
        "user_flows.*": {"queue": "checks"},
        "maintenance.*": {"queue": "default"},
        "github.*": {"queue": "webhooks"},
        "comparisons.*": {"queue": "analysis"},
        "ai.*": {"queue": "analysis"},
        "suggestions.*": {"queue": "analysis"},
        "notifications.*": {"queue": "notifications"},
        "auth.send_email": {"queue": "notifications"},
        "reports.generate": {"queue": "default"},
    },
    beat_schedule={
        "checks-dispatch-due": {
            "task": "checks.dispatch_due",
            "schedule": 15.0,
        },
        "user-flows-dispatch-due": {
            "task": "user_flows.dispatch_due",
            "schedule": 60.0,
        },
        "checks-dispatch-ssl-due": {
            "task": "checks.dispatch_ssl_due",
            "schedule": crontab(minute=15),
        },
        "checks-rollup-hour": {
            "task": "checks.rollup_hour",
            "schedule": crontab(minute=5),
        },
        "comparisons-dispatch-due": {
            "task": "comparisons.dispatch_due",
            "schedule": 60.0,
        },
        "suggestions-dispatch-due-verifications": {
            "task": "suggestions.dispatch_due_verifications",
            "schedule": 300.0,
        },
        "comparisons-compute-baselines": {
            "task": "comparisons.compute_baselines",
            "schedule": crontab(minute=10),
        },
        "maintenance-manage-partitions": {
            "task": "maintenance.manage_partitions",
            "schedule": crontab(hour=1, minute=0),
        },
        "maintenance-retention-cleanup": {
            "task": "maintenance.retention_cleanup",
            "schedule": crontab(hour=2, minute=0),
        },
    },
)

if LOCAL_MODE:
    from app.workers.local_runner import install_local_send_task

    celery_app.conf.task_always_eager = True
    celery_app.conf.task_eager_propagates = False
    install_local_send_task(celery_app)
