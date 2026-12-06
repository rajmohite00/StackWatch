"""FastAPI shared dependencies for settings, Redis, and authentication stubs."""

from __future__ import annotations

from functools import lru_cache

from fastapi import Request
from redis import Redis

from app.core.config import Settings, get_settings
from app.core.errors import UnauthenticatedError


@lru_cache(maxsize=1)
def get_redis_client() -> Redis:
    """Return a cached synchronous Redis client."""
    settings = get_settings()
    return Redis.from_url(settings.redis_url, decode_responses=True)


def get_redis(request: Request) -> Redis:
    """Return the application Redis client."""
    client: Redis | None = getattr(request.app.state, "redis", None)
    return client if client is not None else get_redis_client()


def get_app_settings() -> Settings:
    """FastAPI dependency returning cached settings."""
    return get_settings()


def require_session_cookie_placeholder(request: Request) -> str:
    """Placeholder session extractor until Phase 1 auth module is implemented."""
    token = request.cookies.get("sw_session")
    if not token:
        raise UnauthenticatedError()
    return token
