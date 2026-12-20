"""Isolated, SSRF-guarded Playwright browser session helper.

Playwright is imported lazily so the FastAPI app can start normally in
lightweight environments (e.g. Render free tier with ``FLOW_RUNNER_MODE=github_actions``)
where Chromium is intentionally not installed.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

import structlog

from app.core.errors import BlockedTargetError, ValidationFailedError
from app.core.netguard import resolve_and_check, validate_url
from app.core.redaction import redact_text, strip_url_secrets

logger = structlog.get_logger(__name__)

# Strictly allow only one concurrent headless browser inside a single process
# to avoid RAM spikes on constrained hosts.
_LOCAL_BROWSER_SEMAPHORE = threading.BoundedSemaphore(value=1)

# Resource types blocked when ``block_heavy_assets=True`` to speed up flows
# and significantly reduce Chromium memory consumption.
BLOCKED_RESOURCE_TYPES: frozenset[str] = frozenset({"image", "media", "font"})

# Lightweight Chromium launch arguments for low-memory headless environments.
LIGHTWEIGHT_CHROMIUM_ARGS: tuple[str, ...] = (
    "--no-sandbox",
    "--disable-setuid-sandbox",
    "--disable-dev-shm-usage",
    "--disable-gpu",
    "--disable-extensions",
    "--disable-background-networking",
    "--disable-background-timer-throttling",
    "--disable-breakpad",
    "--disable-component-update",
    "--disable-default-apps",
    "--no-first-run",
    "--no-zygote",
)


class BrowserUnavailableError(RuntimeError):
    """Raised when Playwright or Chromium is not installed or cannot be launched."""


@dataclass(frozen=True, slots=True)
class BrowserSessionConfig:
    """Runtime limits and safety options for a single browser flow execution."""

    headless: bool = True
    viewport_width: int = 1280
    viewport_height: int = 720
    default_timeout_ms: int = 10_000
    navigation_timeout_ms: int = 15_000
    block_heavy_assets: bool = True
    allow_private_targets: bool = False
    acquire_timeout_s: float = 30.0
    user_agent: str = "StackWatch-FlowRunner/1.0"


def is_playwright_available() -> bool:
    """Return True if the Python ``playwright`` package can be imported."""
    try:
        import playwright.sync_api  # noqa: F401
    except ImportError:
        return False
    return True


def is_request_url_allowed(url: str, *, allow_private: bool = False) -> tuple[bool, str | None]:
    """Validate a browser request URL against StackWatch SSRF rules.

    Allows ``about:``, ``data:``, and ``blob:`` internal browser URLs while
    strictly validating every ``http://`` / ``https://`` request (including
    redirects and subresource fetches) via ``netguard``.
    """
    lowered = url.lower()
    if lowered.startswith(("about:", "data:", "blob:")):
        return True, None
    try:
        validate_url(url, allow_private=allow_private)
        resolve_and_check(url, allow_private=allow_private, dns_timeout_s=2.0)
    except (BlockedTargetError, ValidationFailedError) as exc:
        return False, redact_text(str(exc))
    except Exception as exc:  # DNS failure / timeout
        return False, redact_text(f"Target host validation failed: {exc}")
    return True, None


def _attach_request_guard(
    context: Any,
    *,
    allow_private: bool,
    block_heavy_assets: bool,
    blocked_events: list[str],
) -> None:
    """Attach a Playwright route handler enforcing SSRF guards and asset blocking."""

    def _handle_route(route: Any) -> None:
        request = route.request
        resource_type = getattr(request, "resource_type", "")
        if block_heavy_assets and resource_type in BLOCKED_RESOURCE_TYPES:
            route.abort()
            return

        url = str(getattr(request, "url", ""))
        allowed, reason = is_request_url_allowed(url, allow_private=allow_private)
        if not allowed:
            safe_url = strip_url_secrets(url)
            msg = f"Blocked request to {safe_url}: {reason or 'disallowed target'}"
            blocked_events.append(msg)
            logger.warning("user_flow.request_blocked", url=safe_url, reason=reason)
            route.abort("blockedbyclient")
            return

        route.continue_()

    context.route("**/*", _handle_route)


@contextmanager
def open_guarded_browser_page(
    config: BrowserSessionConfig | None = None,
) -> Iterator[tuple[Any, list[str]]]:
    """Launch an isolated headless Chromium page and guarantee cleanup.

    Yields ``(page, blocked_events)``. All outbound HTTP/HTTPS requests are
    validated against ``app.core.netguard`` to prevent SSRF and private-network
    access. Cookies and storage are isolated per execution via a fresh browser
    context and discarded on exit.
    """
    cfg = config or BrowserSessionConfig()

    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise BrowserUnavailableError(
            "Playwright is not installed. Install with: pip install 'playwright>=1.49.0' "
            "&& playwright install chromium"
        ) from exc

    acquired = _LOCAL_BROWSER_SEMAPHORE.acquire(timeout=cfg.acquire_timeout_s)
    if not acquired:
        raise TimeoutError("Browser runner is busy; timed out waiting for execution slot.")

    blocked_events: list[str] = []
    browser: Any = None
    context: Any = None
    page: Any = None

    try:
        with sync_playwright() as pw:
            try:
                browser = pw.chromium.launch(
                    headless=cfg.headless,
                    args=list(LIGHTWEIGHT_CHROMIUM_ARGS),
                )
            except Exception as exc:
                raise BrowserUnavailableError(
                    redact_text(f"Failed to launch Chromium browser: {exc}")
                ) from exc

            context = browser.new_context(
                viewport={"width": cfg.viewport_width, "height": cfg.viewport_height},
                user_agent=cfg.user_agent,
                accept_downloads=False,
                ignore_https_errors=False,
                java_script_enabled=True,
                service_workers="block",
            )
            context.set_default_timeout(cfg.default_timeout_ms)
            context.set_default_navigation_timeout(cfg.navigation_timeout_ms)

            _attach_request_guard(
                context,
                allow_private=cfg.allow_private_targets,
                block_heavy_assets=cfg.block_heavy_assets,
                blocked_events=blocked_events,
            )

            page = context.new_page()
            yield page, blocked_events
    finally:
        for resource in (page, context, browser):
            if resource is not None:
                try:
                    resource.close()
                except Exception:
                    pass
        _LOCAL_BROWSER_SEMAPHORE.release()
