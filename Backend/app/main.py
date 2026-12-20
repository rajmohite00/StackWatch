"""FastAPI application factory."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from redis import Redis
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
import hashlib
import json

# Database selection.
# Use DATABASE_URL from the environment (Supabase PostgreSQL on Render).
# Previously this block FORCED SQLite in production, silently ignoring Supabase:
# on Render free tier the container disk is wiped on every restart/spin-down,
# so every account disappeared and login always failed.
# SQLite is now only a fallback when DATABASE_URL is not set at all.
# This must happen BEFORE any imports that use get_settings().
if not os.getenv("DATABASE_URL", "").strip():
    if os.getenv("APP_ENV") == "production":
        os.environ["DATABASE_URL"] = "sqlite:////data/stackwatch.db"
    else:
        os.environ["DATABASE_URL"] = "sqlite:///./stackwatch.db"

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
from app.modules.user_flows.router import router as user_flows_router
from app.modules.users.router import router as users_router

logger = structlog.get_logger(__name__)


class ResponseCacheMiddleware(BaseHTTPMiddleware):
    """Cache GET responses in Redis for 5 seconds to reduce database load.

    Only active when Redis is connected. The previous version also ran with
    Redis disabled (app.state.redis = None): it consumed the response body, then
    failed on redis.setex and returned the ORIGINAL (now empty) response. Every GET
    except /health and /auth went out with a Content-Length but no body, uvicorn
    aborted the connection, Vercel's proxy answered with a 5xx page, and the site
    showed "Backend API is unavailable".

    The cache key also includes the session cookie now, so one user's cached
    response can never be served to another user.
    """

    async def dispatch(self, request: Request, call_next) -> Response:
        redis_client = getattr(request.app.state, "redis", None)
        if redis_client is None or request.method != "GET":
            return await call_next(request)

        # Don't cache health checks, auth endpoints or docs
        path = request.url.path
        if any(skip in path for skip in ["/health", "/auth/", "/docs", "/redoc"]):
            return await call_next(request)

        session_part = request.cookies.get("sw_session", "") + request.headers.get(
            "authorization", ""
        )
        cache_key = f"api_cache:{path}:{request.url.query}:{session_part}"
        cache_key_hash = hashlib.sha256(cache_key.encode()).hexdigest()

        try:
            cached = redis_client.get(f"response:{cache_key_hash}")
            if cached:
                cached_data = json.loads(cached)
                headers = dict(cached_data.get("headers", {}))
                headers["X-Cache"] = "HIT"
                return Response(
                    content=cached_data["content"],
                    status_code=cached_data.get("status_code", 200),
                    headers=headers,
                    media_type=cached_data.get("media_type", "application/json"),
                )
        except Exception:
            pass  # cache miss / Redis hiccup -> serve normally

        response = await call_next(request)
        if response.status_code != 200:
            return response

        # Read the body once and ALWAYS return a fresh Response built from it.
        body = b""
        async for chunk in response.body_iterator:
            body += chunk if isinstance(chunk, bytes) else chunk.encode("utf-8")

        headers = {
            k: v for k, v in response.headers.items() if k.lower() != "content-length"
        }
        try:
            cache_data = {
                "content": body.decode("utf-8"),
                "status_code": response.status_code,
                "headers": headers,
                "media_type": response.media_type,
            }
            redis_client.setex(f"response:{cache_key_hash}", 5, json.dumps(cache_data))
        except Exception:
            pass  # caching is best-effort

        headers["X-Cache"] = "MISS"
        return Response(
            content=body,
            status_code=response.status_code,
            headers=headers,
            media_type=response.media_type,
        )


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    
    # Only try to connect to Redis if URL is provided
    if settings.redis_url and settings.redis_url.strip():
        try:
            redis_client = Redis.from_url(settings.redis_url, decode_responses=True)
            # Test the connection
            redis_client.ping()
            app.state.redis = redis_client
            logger.info("Redis connection established successfully")
        except Exception as e:
            logger.warning("Failed to connect to Redis (continuing without it)", error=str(e))
            app.state.redis = None
    else:
        logger.info("Redis URL not configured (skipping)")
        app.state.redis = None
    
    # Run database migrations on startup (skip for now - manual migration needed)
    logger.info("Creating database tables if they don't exist...")
    try:
        from sqlalchemy import text as sa_text

        from app.core.db import Base, get_engine
        engine = get_engine()
        logger.info("Database backend", dialect=engine.dialect.name)
        
        # Only create PostgreSQL extensions if using PostgreSQL
        if engine.dialect.name == "postgresql":
            # users.email uses CITEXT; gen_random_uuid() needs pgcrypto on older PG.
            for ext in ("citext", "pgcrypto"):
                try:
                    with engine.begin() as conn:
                        conn.execute(sa_text(f"CREATE EXTENSION IF NOT EXISTS {ext}"))
                except Exception as e:
                    logger.warning(f"Failed to create extension {ext}", error=str(e))
        
        # Create all tables
        Base.metadata.create_all(engine)
        logger.info("Database tables ready")
    except Exception as e:
        logger.warning("Table creation skipped (will create on first request)", error=str(e))
        import traceback
        logger.warning("Table creation traceback", traceback=traceback.format_exc())
    
    # Without Redis there is no Celery beat/worker: run the periodic schedule
    # (monitor checks, SSL checks, rollups, cleanup) inside this process instead.
    local_beat = None
    from app.workers.celery_app import LOCAL_MODE, celery_app

    if (
        LOCAL_MODE
        and settings.app_env != "test"
        and os.getenv("LOCAL_SCHEDULER", "true").lower() != "false"
    ):
        from app.workers.local_runner import LocalBeat

        local_beat = LocalBeat(celery_app)
        local_beat.start()

    logger.info("api.started", app_env=settings.app_env, local_tasks=LOCAL_MODE)
    try:
        yield
    finally:
        if local_beat is not None:
            local_beat.stop()
        if app.state.redis:
            app.state.redis.close()
        logger.info("api.stopped")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the StackWatch FastAPI application."""
    cfg = settings or get_settings()
    configure_logging(cfg.log_level)

    is_prod = cfg.app_env == "production"
    app = FastAPI(
        title=cfg.app_name,
        version=cfg.app_version,
        openapi_url=None if is_prod else "/api/v1/openapi.json",
        docs_url=None if is_prod else "/api/v1/docs",
        redoc_url=None if is_prod else "/api/v1/redoc",
        lifespan=_lifespan,
    )
    app.state.settings = cfg

    register_exception_handlers(app)

    # Add CORS middleware to allow frontend requests
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[cfg.public_app_url],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Starlette executes middleware in reverse registration order:
    # ResponseCache -> RequestContext -> SecurityHeaders -> CSRF -> route handler
    app.add_middleware(ResponseCacheMiddleware)  # Cache GET responses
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
    app.include_router(user_flows_router, prefix="/api/v1")
    if cfg.app_env == "test":
        app.include_router(test_support_router, prefix="/api/v1")

    return app


app = create_app()
