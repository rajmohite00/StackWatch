"""Database partition and retention maintenance Celery tasks."""

from __future__ import annotations

from datetime import timedelta

import structlog
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import session_scope
from app.core.time import utcnow
from app.workers.celery_app import celery_app

logger = structlog.get_logger(__name__)

RAW_RETENTION_DAYS = 30
ROLLUP_RETENTION_DAYS = 396  # ~13 months
SOFT_DELETE_RETENTION_DAYS = 30
TOKEN_RETENTION_DAYS = 7
SESSION_RETENTION_DAYS = 30
SSL_AND_DELIVERY_RETENTION_DAYS = 90
AUDIT_RETENTION_DAYS = 365


def manage_check_partitions(db: Session) -> dict[str, int]:
    """Create daily partitions 7 days ahead and drop partitions older than 30 days."""
    today = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    existing = db.scalars(
        text(
            "SELECT tablename FROM pg_tables "
            "WHERE schemaname = 'public' AND tablename LIKE 'check_results_p%'"
        )
    ).all()
    existing_set = {str(name) for name in existing}
    created = 0
    for offset in range(0, 8):
        day = today + timedelta(days=offset)
        next_day = day + timedelta(days=1)
        part_name = f"check_results_p{day.strftime('%Y%m%d')}"
        if part_name not in existing_set:
            db.execute(
                text(
                    f"CREATE TABLE IF NOT EXISTS {part_name} PARTITION OF check_results "
                    f"FOR VALUES FROM ('{day.isoformat()}') TO ('{next_day.isoformat()}')"
                )
            )
        created += 1

    cutoff_str = (today - timedelta(days=RAW_RETENTION_DAYS)).strftime("%Y%m%d")
    dropped = 0
    for table_name in existing:
        suffix = str(table_name).removeprefix("check_results_p")
        if len(suffix) == 8 and suffix.isdigit() and suffix < cutoff_str:
            db.execute(text(f"DROP TABLE IF EXISTS {table_name}"))
            dropped += 1
    return {"created": created, "dropped": dropped}


def run_retention_cleanup(db: Session) -> None:
    """Enforce retention rules across rollups, soft-deleted records, sessions, tokens, and audit."""
    now = utcnow()
    db.execute(
        text("DELETE FROM check_rollups_hourly WHERE bucket_start < :cutoff"),
        {"cutoff": now - timedelta(days=ROLLUP_RETENTION_DAYS)},
    )
    db.execute(
        text("DELETE FROM monitors WHERE deleted_at IS NOT NULL AND deleted_at < :cutoff"),
        {"cutoff": now - timedelta(days=SOFT_DELETE_RETENTION_DAYS)},
    )
    db.execute(
        text("DELETE FROM projects WHERE deleted_at IS NOT NULL AND deleted_at < :cutoff"),
        {"cutoff": now - timedelta(days=SOFT_DELETE_RETENTION_DAYS)},
    )
    db.execute(
        text(
            "DELETE FROM user_sessions "
            "WHERE (revoked_at IS NOT NULL AND revoked_at < :cutoff) "
            "OR expires_at < :cutoff"
        ),
        {"cutoff": now - timedelta(days=SESSION_RETENTION_DAYS)},
    )
    db.execute(
        text(
            "DELETE FROM email_tokens "
            "WHERE (used_at IS NOT NULL AND used_at < :cutoff) "
            "OR expires_at < :cutoff"
        ),
        {"cutoff": now - timedelta(days=TOKEN_RETENTION_DAYS)},
    )
    db.execute(
        text("DELETE FROM audit_logs WHERE created_at < :cutoff"),
        {"cutoff": now - timedelta(days=AUDIT_RETENTION_DAYS)},
    )
    db.execute(
        text("DELETE FROM ssl_checks WHERE checked_at < :cutoff"),
        {"cutoff": now - timedelta(days=SSL_AND_DELIVERY_RETENTION_DAYS)},
    )
    db.execute(
        text("DELETE FROM notification_deliveries WHERE created_at < :cutoff"),
        {"cutoff": now - timedelta(days=SSL_AND_DELIVERY_RETENTION_DAYS)},
    )
    db.execute(
        text("DELETE FROM github_webhook_deliveries WHERE received_at < :cutoff"),
        {"cutoff": now - timedelta(days=SOFT_DELETE_RETENTION_DAYS)},
    )
    db.execute(
        text("DELETE FROM reports WHERE expires_at < :now"),
        {"now": now},
    )
    # Purge source_file excerpts inside ai_analyses.evidence older than 90 days.
    expired_cutoff = now - timedelta(days=SSL_AND_DELIVERY_RETENTION_DAYS)
    expired_rows = db.execute(
        text(
            "SELECT id, evidence FROM ai_analyses "
            "WHERE used_source_code = true AND created_at < :cutoff"
        ),
        {"cutoff": expired_cutoff},
    ).all()
    for row_id, raw_ev in expired_rows:
        if not isinstance(raw_ev, list):
            continue
        changed = False
        cleaned = []
        for item in raw_ev:
            if isinstance(item, dict) and item.get("kind") == "source_file":
                data_obj = item.get("data")
                if not (isinstance(data_obj, dict) and data_obj.get("expired") is True):
                    cleaned.append({**item, "data": {"expired": True, "reason": "[expired]"}})
                    changed = True
                    continue
            cleaned.append(item)
        if changed:
            import json

            db.execute(
                text("UPDATE ai_analyses SET evidence = CAST(:ev AS jsonb) WHERE id = :id"),
                {"id": row_id, "ev": json.dumps(cleaned)},
            )


@celery_app.task(name="maintenance.manage_partitions", queue="default", soft_time_limit=300)
def manage_partitions() -> dict[str, int]:
    """Create upcoming daily partitions for check_results and drop expired ones."""
    logger.info("task.started", task_name="maintenance.manage_partitions")
    with session_scope() as db:
        result = manage_check_partitions(db)
    logger.info("task.finished", task_name="maintenance.manage_partitions", **result)
    return result


@celery_app.task(name="maintenance.retention_cleanup", queue="default", soft_time_limit=600)
def retention_cleanup() -> None:
    """Prune expired rows per retention policy."""
    logger.info("task.started", task_name="maintenance.retention_cleanup")
    with session_scope() as db:
        run_retention_cleanup(db)
    logger.info("task.finished", task_name="maintenance.retention_cleanup")
