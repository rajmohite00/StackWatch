"""Health and public metadata API routes."""

from __future__ import annotations

from pathlib import Path

from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Depends, Request, Response, status
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings, get_settings
from app.core.db import get_engine
from app.core.deps import get_redis
from app.modules.meta.schemas import (
    FeatureFlagsRead,
    HealthLiveRead,
    HealthReadyChecks,
    HealthReadyRead,
    LimitsRead,
    MetaRead,
)

router = APIRouter(tags=["meta"])

_ALEMBIC_INI = Path(__file__).resolve().parents[3] / "alembic.ini"


def _get_expected_alembic_heads() -> set[str]:
    if not _ALEMBIC_INI.exists():
        return set()
    cfg = AlembicConfig(str(_ALEMBIC_INI))
    cfg.set_main_option("script_location", str(_ALEMBIC_INI.parent / "alembic"))
    script = ScriptDirectory.from_config(cfg)
    return set(script.get_heads())


@router.get("/health/live", response_model=HealthLiveRead)
def health_live() -> HealthLiveRead:
    """Liveness probe: returns 200 when the API process is responsive."""
    return HealthLiveRead(status="ok")


@router.get("/health/ready", response_model=HealthReadyRead)
def health_ready(
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> HealthReadyRead:
    """Readiness probe: verify PostgreSQL, Redis, and Alembic head revision."""
    db_status = "ok"
    migrations_status = "ok"
    redis_status = "ok"

    try:
        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            expected_heads = _get_expected_alembic_heads()
            if expected_heads:
                rows = conn.execute(text("SELECT version_num FROM alembic_version")).fetchall()
                current_heads = {row[0] for row in rows}
                if current_heads != expected_heads:
                    migrations_status = "out_of_date"
    except SQLAlchemyError:
        db_status = "error"
        migrations_status = "unknown"

    try:
        redis_client = get_redis(request)
        if redis_client is None:
            redis_status = "disabled"
        else:
            redis_client.ping()
    except (RedisError, ValueError):
        redis_status = "error"

    all_ok = (
        db_status == "ok"
        and redis_status in {"ok", "disabled"}
        and migrations_status == "ok"
    )
    if not all_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return HealthReadyRead(
        status="ok" if all_ok else "unavailable",
        checks=HealthReadyChecks(
            database=db_status,
            redis=redis_status,
            migrations=migrations_status,
        ),
    )


@router.get("/meta", response_model=MetaRead)
def get_meta(settings: Settings = Depends(get_settings)) -> MetaRead:
    """Return public application name, version, feature flags, and default limits."""
    return MetaRead(
        app_name=settings.app_name,
        version=settings.app_version,
        features=FeatureFlagsRead(
            ai=settings.ai_enabled,
            github=settings.feature_github,
            code_suggestions=settings.feature_code_suggestions,
        ),
        limits=LimitsRead(
            organizations_per_user=settings.limit_orgs_per_user,
            members_per_organization=settings.limit_members_per_org,
            projects_per_organization=settings.limit_projects_per_org,
            monitors_per_organization=settings.limit_monitors_per_org,
            min_check_interval_seconds=settings.limit_min_check_interval_seconds,
            notification_channels_per_organization=settings.limit_notification_channels_per_org,
            ai_analyses_per_day=settings.ai_daily_analysis_limit_per_org,
            code_suggestions_per_day=settings.ai_daily_suggestion_limit_per_org,
            reports_per_day=settings.limit_reports_per_org_per_day,
        ),
    )
