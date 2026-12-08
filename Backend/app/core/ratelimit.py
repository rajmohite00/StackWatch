"""Redis sliding-window rate limiter and FastAPI dependency."""

from __future__ import annotations

import time
from collections.abc import Callable

import structlog
from fastapi import Request, Response
from redis import Redis
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.errors import RateLimitedError, ServiceUnavailableError

logger = structlog.get_logger(__name__)


def check_rate_limit(
    redis_client: Redis,
    *,
    key: str,
    limit: int,
    window_seconds: int,
    fail_closed: bool = False,
) -> tuple[int, int]:
    """Enforce a sliding-window limit in Redis.

    Returns (limit, remaining). Raises RateLimitedError on exceeded quota.
    """
    settings = get_settings()
    if not settings.rate_limit_enabled:
        return limit, limit

    now_ms = int(time.time() * 1000)
    window_start_ms = now_ms - (window_seconds * 1000)
    redis_key = f"rl:{key}"

    try:
        pipe = redis_client.pipeline(transaction=True)
        pipe.zremrangebyscore(redis_key, 0, window_start_ms)
        pipe.zcard(redis_key)
        pipe.zadd(redis_key, {f"{now_ms}-{time.monotonic_ns()}": now_ms})
        pipe.expire(redis_key, window_seconds + 1)
        results = pipe.execute()
        current_count = int(results[1])
    except RedisError as exc:
        logger.error("ratelimit.redis_error", key=key, fail_closed=fail_closed, error=str(exc))
        if fail_closed:
            raise ServiceUnavailableError("Rate limiter unavailable.") from exc
        return limit, limit

    if current_count >= limit:
        raise RateLimitedError(
            retry_after=window_seconds,
            headers={
                "X-RateLimit-Limit": str(limit),
                "X-RateLimit-Remaining": "0",
            },
        )

    remaining = max(0, limit - (current_count + 1))
    return limit, remaining


def rate_limit_dependency(
    *,
    scope: str,
    limit: int,
    window_seconds: int,
    fail_closed: bool = False,
    key_fn: Callable[[Request], str] | None = None,
) -> Callable[[Request, Response], None]:
    """Build a FastAPI dependency that checks a rate limit and sets response headers."""

    def _dependency(request: Request, response: Response) -> None:
        effective_settings = getattr(request.app.state, "settings", None) or get_settings()
        if not effective_settings.rate_limit_enabled:
            return

        redis_client: Redis | None = getattr(request.app.state, "redis", None)
        if redis_client is None:
            # Redis not configured at all (e.g. Render free tier): skip limiting instead
            # of blocking every login with 503. Fail closed only when Redis is configured
            # but unreachable.
            if not (effective_settings.redis_url or "").strip():
                return
            if fail_closed:
                raise ServiceUnavailableError("Rate limiter unavailable.")
            return

        client_ip = request.client.host if request.client else "unknown"
        identifier = key_fn(request) if key_fn else client_ip
        effective_limit = (
            max(limit, 100)
            if effective_settings.app_env == "development"
            and client_ip in {"127.0.0.1", "::1", "localhost"}
            and scope.startswith("auth_")
            else limit
        )
        max_limit, remaining = check_rate_limit(
            redis_client,
            key=f"{scope}:{identifier}",
            limit=effective_limit,
            window_seconds=window_seconds,
            fail_closed=fail_closed,
        )
        response.headers["X-RateLimit-Limit"] = str(max_limit)
        response.headers["X-RateLimit-Remaining"] = str(remaining)

    return _dependency
