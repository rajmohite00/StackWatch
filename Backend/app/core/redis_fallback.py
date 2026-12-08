"""Helpers for running without Redis (Render free tier: REDIS_URL empty or broken).

* ``optional_redis_client()`` returns a working Redis client, or None when Redis is not
  configured or not reachable. Background tasks used ``Redis.from_url(settings.redis_url)``
  directly, which raises ValueError when REDIS_URL is empty and crashed the task.
* ``local_store`` is a tiny in-process key/value store with expiry, used as a fallback
  for short-lived single-use values (OAuth state nonces, alert de-duplication) when
  Redis is unavailable. The API runs as a single process on Render, so this is enough.
"""

from __future__ import annotations

import threading
import time

import structlog
from redis import Redis

from app.core.config import get_settings

logger = structlog.get_logger(__name__)


def optional_redis_client() -> Redis | None:
    """Return a connected Redis client, or None when Redis is missing/unreachable."""
    url = (get_settings().redis_url or "").strip()
    if not url:
        return None
    try:
        client = Redis.from_url(
            url, decode_responses=True, socket_connect_timeout=3, socket_timeout=3
        )
        client.ping()
        return client
    except Exception as exc:  # wrong password, DNS, timeout, bad URL, ...
        logger.warning("redis.unavailable", error=str(exc)[:200])
        return None


class _LocalTTLStore:
    def __init__(self) -> None:
        self._items: dict[str, float] = {}
        self._lock = threading.Lock()

    def _purge(self, now: float) -> None:
        expired = [key for key, exp in self._items.items() if exp <= now]
        for key in expired:
            del self._items[key]

    def set_nx(self, key: str, ttl_seconds: int) -> bool:
        """Store key if absent (or expired). Returns True when it was stored."""
        now = time.monotonic()
        with self._lock:
            self._purge(now)
            if key in self._items:
                return False
            self._items[key] = now + ttl_seconds
            return True

    def pop(self, key: str) -> bool:
        """Remove key. Returns True when it existed and had not expired."""
        now = time.monotonic()
        with self._lock:
            exp = self._items.pop(key, None)
            return exp is not None and exp > now


local_store = _LocalTTLStore()
