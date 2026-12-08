"""In-process task runner + scheduler used when no Celery broker (Redis) is configured.

Why this exists
---------------
On the Render free tier the app runs without Redis, and Celery fell back to the
``memory://`` broker. That broker only lives inside ONE process, so:

* every ``celery_app.send_task(...)`` made by the API (verify email, password reset,
  alert emails, "send test notification") was queued in the API's own memory and
  never reached the separate ``celery worker`` process -> no email was ever sent;
* ``celery beat`` queued the periodic monitor checks in ITS own memory -> the
  worker never ran them, so monitors were never checked and no alerts fired.

Without a broker we now run tasks inside the API process on a small thread pool,
and a lightweight thread replaces ``celery beat`` for the periodic schedule.
With ``CELERY_BROKER_URL`` set (e.g. Upstash Redis) none of this is used and the
normal Celery worker/beat processes take over again.
"""

from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

import structlog
from celery import Celery
from celery.schedules import maybe_schedule

logger = structlog.get_logger(__name__)

_MAX_WORKERS = int(os.getenv("LOCAL_TASK_WORKERS", "6"))

_executor: ThreadPoolExecutor | None = None
_executor_lock = threading.Lock()
_tasks_loaded = False
_tasks_lock = threading.Lock()


class _LocalTaskHandle:
    """Minimal stand-in for celery.result.AsyncResult returned by send_task."""

    def __init__(self, name: str) -> None:
        self.task_name = name
        self.id = None


def _get_executor() -> ThreadPoolExecutor:
    global _executor
    with _executor_lock:
        if _executor is None:
            _executor = ThreadPoolExecutor(
                max_workers=_MAX_WORKERS, thread_name_prefix="sw-task"
            )
        return _executor


def _ensure_tasks_loaded(app: Celery) -> None:
    """Import the task modules (Celery ``include``) once, lazily, to register tasks."""
    global _tasks_loaded
    if _tasks_loaded:
        return
    with _tasks_lock:
        if not _tasks_loaded:
            app.loader.import_default_modules()
            _tasks_loaded = True


def _run_task(app: Celery, name: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> None:
    try:
        _ensure_tasks_loaded(app)
        task = app.tasks.get(name)
        if task is None:
            logger.warning("local_task.unknown", task_name=name)
            return
        # task_always_eager is on, so apply() runs here and honours autoretry/max_retries.
        result = task.apply(args=args, kwargs=kwargs)
        if result.failed():
            logger.warning("local_task.failed", task_name=name, error=repr(result.result))
    except Exception as exc:  # never let a background task kill the thread pool
        logger.exception("local_task.crashed", task_name=name, error=str(exc))


def _seconds_until(eta: datetime) -> float:
    if eta.tzinfo is None:
        eta = eta.replace(tzinfo=timezone.utc)
    return max(0.0, (eta - datetime.now(timezone.utc)).total_seconds())


def install_local_send_task(app: Celery) -> None:
    """Make ``app.send_task`` execute tasks in-process on a background thread pool."""

    def send_task(
        name: str,
        args: Any = None,
        kwargs: Any = None,
        countdown: float | None = None,
        eta: datetime | None = None,
        **_options: Any,
    ) -> _LocalTaskHandle:
        task_args = tuple(args or ())
        task_kwargs = dict(kwargs or {})
        delay = float(countdown or 0)
        if eta is not None:
            delay = _seconds_until(eta)

        def submit() -> None:
            _get_executor().submit(_run_task, app, name, task_args, task_kwargs)

        if delay > 0:
            timer = threading.Timer(delay, submit)
            timer.daemon = True
            timer.start()
        else:
            submit()
        return _LocalTaskHandle(name)

    app.send_task = send_task  # type: ignore[method-assign]


class LocalBeat:
    """Tiny replacement for ``celery beat`` that runs inside the API process."""

    def __init__(self, app: Celery, tick_seconds: float = 1.0) -> None:
        self._app = app
        self._tick = tick_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._loop, name="sw-local-beat", daemon=True)
        self._thread.start()
        logger.info("local_beat.started", entries=len(self._app.conf.beat_schedule or {}))

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None

    def _loop(self) -> None:
        entries: list[list[Any]] = []
        for name, entry in (self._app.conf.beat_schedule or {}).items():
            schedule = maybe_schedule(entry["schedule"], app=self._app)
            entries.append(
                [
                    name,
                    schedule,
                    entry["task"],
                    tuple(entry.get("args", ())),
                    dict(entry.get("kwargs", {})),
                    schedule.now(),
                ]
            )

        while not self._stop.wait(self._tick):
            for item in entries:
                name, schedule, task_name, args, kwargs, last_run_at = item
                try:
                    is_due, _next = schedule.is_due(last_run_at)
                    if not is_due:
                        continue
                    item[5] = schedule.now()
                    self._app.send_task(task_name, args=args, kwargs=kwargs)
                except Exception as exc:
                    logger.warning("local_beat.entry_failed", entry=name, error=str(exc))
