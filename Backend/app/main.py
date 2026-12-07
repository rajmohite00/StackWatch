"""FastAPI application factory."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from redis import Redis

from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import (
    CSRFMiddleware,
    RequestContextMiddleware,
    SecurityHeadersMiddleware,
)
from app.modules.ai.router import router as ai_router
from app.modules.audit.router import router as audit_router
from app.modules.auth.router import router as auth_router
from app.modules.auth.router import user_security_router
from app.modules.checks.router import router as checks_router
from app.modules.comparisons.router import router as comparisons_router
from app.modules.deployments.router import router as deployments_router
from app.modules.error_events.router import router as error_events_router
from app.modules.github.router import router as github_router
from app.modules.incidents.router import router as incidents_router
from app.modules.meta.router import router as meta_router
from app.modules.meta.test_support_router import router as test_support_router
from app.modules.monitors.router import router as monitors_router
from app.modules.notifications.router import router as notifications_router
from app.modules.organizations.router import router as organizations_router
from app.modules.projects.router import router as projects_router
from app.modules.reports.router import router as reports_router
from app.modules.suggestions.router import router as suggestions_router
from app.modules.users.router import router as users_router

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    redis_client = Redis.from_url(settings.redis_url, decode_responses=True)
    app.state.redis = redis_client
    logger.info("api.started", app_env=settings.app_env)
    try:
        yield
    finally:
        redis_client.close()
        logger.info("api.stopped")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the StackWatch FastAPI application."""
    cfg = settings or get_settings()
    configure_logging(cfg.log_level)

    is_prod = cfg.app_env == "production"
    app = FastAPI(
        title=cfg.app_name,
        version=cfg.app_version,
        openapi_url="/api/v1/openapi.json",
        docs_url=None if is_prod else "/api/v1/docs",
        redoc_url=None if is_prod else "/api/v1/redoc",
        lifespan=_lifespan,
    )
    app.state.settings = cfg

    register_exception_handlers(app)

    # Starlette executes middleware in reverse registration order:
    # RequestContext -> SecurityHeaders -> CSRF -> route handler
    app.add_middleware(CSRFMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestContextMiddleware)

    app.include_router(meta_router, prefix="/api/v1")
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(user_security_router, prefix="/api/v1")
    app.include_router(users_router, prefix="/api/v1")
    app.include_router(organizations_router, prefix="/api/v1")
    app.include_router(projects_router, prefix="/api/v1")
    app.include_router(monitors_router, prefix="/api/v1")
    app.include_router(checks_router, prefix="/api/v1")
    app.include_router(incidents_router, prefix="/api/v1")
    app.include_router(ai_router, prefix="/api/v1")
    app.include_router(suggestions_router, prefix="/api/v1")
    app.include_router(notifications_router, prefix="/api/v1")
    app.include_router(reports_router, prefix="/api/v1")
    app.include_router(audit_router, prefix="/api/v1")
    app.include_router(github_router, prefix="/api/v1")
    app.include_router(deployments_router, prefix="/api/v1")
    app.include_router(error_events_router, prefix="/api/v1")
    app.include_router(comparisons_router, prefix="/api/v1")
    if cfg.app_env == "test":
        app.include_router(test_support_router, prefix="/api/v1")

    return app


app = create_app()
