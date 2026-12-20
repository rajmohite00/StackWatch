"""Playwright step-by-step User Flow execution engine."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from urllib.parse import urljoin

import structlog

from app.core.redaction import redact_text, strip_url_secrets
from app.core.time import utcnow
from app.modules.user_flows.browser import (
    BrowserSessionConfig,
    BrowserUnavailableError,
    is_request_url_allowed,
    open_guarded_browser_page,
)
from app.modules.user_flows.enums import FlowRunStatus, FlowStepStatus, FlowStepType

logger = structlog.get_logger(__name__)

_SECRET_TEMPLATE_RE = re.compile(r"\{\{\s*secret\.([A-Z][A-Z0-9_]{1,47})\s*\}\}")


@dataclass(frozen=True, slots=True)
class StepSpec:
    """Immutable step instruction passed to the Playwright executor."""

    step_order: int
    name: str
    step_type: FlowStepType
    selector: str | None = None
    value: str | None = None
    expected_value: str | None = None
    timeout_ms: int = 10_000
    config: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class StepUpdateEvent:
    """Emitted as each step transitions status so the UI can show live progress."""

    step_order: int
    step_name: str
    step_type: FlowStepType
    status: FlowStepStatus
    duration_ms: int | None = None
    error_message: str | None = None
    page_url: str | None = None
    timestamp: datetime = field(default_factory=utcnow)


@dataclass(slots=True)
class FlowExecutionResult:
    """Final aggregated outcome of executing a user flow."""

    status: FlowRunStatus
    duration_ms: int
    completed_steps: int
    total_steps: int
    failed_step_order: int | None = None
    failed_step_name: str | None = None
    error_message: str | None = None
    diagnostics: dict[str, Any] = field(default_factory=dict)


def _substitute_secrets(raw: str | None, secrets: dict[str, str]) -> str:
    """Replace ``{{secret.KEY}}`` placeholders with decrypted test values."""
    if not raw:
        return ""

    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in secrets:
            raise ValueError(f"Referenced secret '{{{{secret.{key}}}}}' is not configured.")
        return secrets[key]

    return _SECRET_TEMPLATE_RE.sub(_replace, raw)


def _mask_secret_values(text: str, secrets: dict[str, str]) -> str:
    """Ensure none of the flow's secret values ever appear in error messages or logs."""
    sanitized = text
    for val in secrets.values():
        if val and len(val) >= 3:
            sanitized = sanitized.replace(val, "[REDACTED]")
    return redact_text(sanitized)


def _resolve_target_url(base_url: str, raw_target: str | None, fallback_path: str) -> str:
    target = (raw_target or "").strip()
    if not target:
        return urljoin(base_url.rstrip("/") + "/", fallback_path.lstrip("/"))
    if target.startswith(("http://", "https://")):
        return target
    return urljoin(base_url.rstrip("/") + "/", target.lstrip("/"))


_HTML_TAGS: frozenset[str] = frozenset(
    {
        "a", "article", "aside", "body", "button", "div", "footer", "form",
        "h1", "h2", "h3", "h4", "h5", "h6", "header", "img", "input", "label",
        "li", "main", "nav", "ol", "p", "section", "select", "span", "svg",
        "table", "tbody", "td", "textarea", "th", "thead", "tr", "ul",
    }
)


def normalize_selector(raw: str) -> str:
    """Make beginner-friendly selectors work reliably in Playwright.

    - Plain text without CSS syntax (e.g. ``My Orders``) -> ``text=My Orders >> visible=true``
    - ``text=...`` without ``visible=`` -> appends ``>> visible=true`` to skip hidden mobile menus.
    - Explicit CSS selectors (``#id``, ``.cls``, ``input[...]``, ``h1``, ``nav``) pass through unchanged.
    """
    sel = raw.strip()
    if not sel:
        return sel
    if sel.startswith("text="):
        return sel if "visible=" in sel else f"{sel} >> visible=true"
    if sel.lower() in _HTML_TAGS:
        return sel
    css_markers = ("#", ".", "[", "]", "=", ">", ":", "(", ")", "/", "@", "*")
    if not any(ch in sel for ch in css_markers):
        return f"text={sel} >> visible=true"
    return sel


def _execute_single_step(
    page: Any,
    step: StepSpec,
    *,
    base_url: str,
    start_path: str,
    secrets: dict[str, str],
    allow_private: bool,
) -> None:
    timeout = step.timeout_ms
    step_type = step.step_type

    if step_type == FlowStepType.NAVIGATE:
        raw_val = _substitute_secrets(step.value, secrets) if step.value else None
        target_url = _resolve_target_url(base_url, raw_val, start_path)
        allowed, reason = is_request_url_allowed(target_url, allow_private=allow_private)
        if not allowed:
            raise ValueError(f"Navigation blocked by SSRF guard: {reason or 'disallowed target'}")
        response = page.goto(target_url, wait_until="domcontentloaded", timeout=timeout)
        if response is not None and response.status >= 400:
            raise AssertionError(
                f"Page returned HTTP {response.status} for {strip_url_secrets(target_url)}"
            )
        return

    if step_type == FlowStepType.CLICK:
        assert step.selector
        page.locator(normalize_selector(step.selector)).first.click(timeout=timeout)
        return

    if step_type == FlowStepType.ENTER_TEXT:
        assert step.selector
        text_value = _substitute_secrets(step.value, secrets)
        page.locator(normalize_selector(step.selector)).first.fill(text_value, timeout=timeout)
        return

    if step_type == FlowStepType.SELECT_OPTION:
        assert step.selector
        option_value = _substitute_secrets(step.value, secrets)
        page.locator(normalize_selector(step.selector)).first.select_option(option_value, timeout=timeout)
        return

    if step_type == FlowStepType.WAIT_FOR_ELEMENT:
        assert step.selector
        state = str(step.config.get("state") or "visible")
        if state not in ("visible", "attached", "hidden", "detached"):
            state = "visible"
        page.locator(normalize_selector(step.selector)).first.wait_for(state=state, timeout=timeout)
        return

    if step_type == FlowStepType.VERIFY_ELEMENT_EXISTS:
        assert step.selector
        page.locator(normalize_selector(step.selector)).first.wait_for(state="visible", timeout=timeout)
        return

    if step_type == FlowStepType.VERIFY_TEXT:
        expected = _substitute_secrets(step.expected_value, secrets)
        if not expected:
            raise ValueError("verify_text step requires expected_value.")
        match_mode = str(step.config.get("match_mode") or "contains").lower()
        target_locator = (
            page.locator(normalize_selector(step.selector)).first
            if step.selector
            else page.locator("body")
        )
        # Auto-wait up to timeout_ms so users never need a manual Wait step after click/submit.
        deadline = time.monotonic() + (timeout / 1000.0)
        while True:
            try:
                actual = target_locator.inner_text(timeout=min(timeout, 2_000))
            except Exception:
                actual = ""
            matched = (
                actual.strip() == expected.strip()
                if match_mode == "equals"
                else expected.lower() in actual.lower()
            )
            if matched:
                return
            if time.monotonic() >= deadline:
                if match_mode == "equals":
                    raise AssertionError(f"Expected exact text '{expected}', did not match.")
                raise AssertionError(f"Expected text '{expected}' was not found on the page.")
            time.sleep(0.25)

    if step_type == FlowStepType.VERIFY_URL:
        expected = _substitute_secrets(step.expected_value, secrets)
        if not expected:
            raise ValueError("verify_url step requires expected_value.")
        match_mode = str(step.config.get("match_mode") or "contains").lower()
        deadline = time.monotonic() + (timeout / 1000.0)
        while True:
            raw_current = str(page.url)
            matched = (
                raw_current == expected
                if match_mode == "equals"
                else (
                    raw_current.startswith(expected)
                    if match_mode == "starts_with"
                    else expected in raw_current
                )
            )
            if matched:
                return
            if time.monotonic() >= deadline:
                current = strip_url_secrets(raw_current)
                raise AssertionError(
                    f"URL check failed ({match_mode}): expected '{expected}', got '{current}'."
                )
            time.sleep(0.25)

    if step_type == FlowStepType.VERIFY_PAGE_LOADED:
        page.wait_for_load_state("domcontentloaded", timeout=timeout)
        if step.expected_value:
            expected_title = _substitute_secrets(step.expected_value, secrets)
            actual_title = str(page.title() or "")
            if expected_title.lower() not in actual_title.lower():
                raise AssertionError(
                    f"Page title '{actual_title}' does not contain '{expected_title}'."
                )
        return

    raise ValueError(f"Unsupported step type: {step_type}")


def execute_flow(
    *,
    base_url: str,
    start_path: str,
    steps: list[StepSpec],
    secrets: dict[str, str] | None = None,
    block_heavy_assets: bool = True,
    allow_private_targets: bool = False,
    total_timeout_ms: int = 60_000,
    on_step_update: Callable[[StepUpdateEvent], None] | None = None,
) -> FlowExecutionResult:
    """Execute ordered steps in an isolated headless Chromium session."""
    secret_map = dict(secrets or {})
    ordered_steps = sorted(steps, key=lambda s: s.step_order)
    total_steps = len(ordered_steps)
    run_start = time.monotonic()
    deadline = run_start + (total_timeout_ms / 1000.0)
    completed_steps = 0
    diagnostics: dict[str, Any] = {
        "console_errors": [],
        "page_errors": [],
        "blocked_requests": [],
    }

    def _emit(event: StepUpdateEvent) -> None:
        if on_step_update is not None:
            try:
                on_step_update(event)
            except Exception as exc:
                logger.warning("user_flow.step_callback_failed", error=str(exc))

    browser_cfg = BrowserSessionConfig(
        headless=True,
        block_heavy_assets=block_heavy_assets,
        allow_private_targets=allow_private_targets,
        default_timeout_ms=min(10_000, total_timeout_ms),
        navigation_timeout_ms=min(15_000, total_timeout_ms),
    )

    try:
        with open_guarded_browser_page(browser_cfg) as (page, blocked_events):
            # Capture safe, capped console and page errors for debugging & AI analysis.
            def _on_console(msg: Any) -> None:
                if getattr(msg, "type", "") != "error" or len(diagnostics["console_errors"]) >= 10:
                    return
                text = str(msg.text)
                if block_heavy_assets and "net::ERR_FAILED" in text:
                    return
                diagnostics["console_errors"].append(
                    _mask_secret_values(text[:300], secret_map)
                )

            def _on_pageerror(err: Any) -> None:
                if len(diagnostics["page_errors"]) < 10:
                    diagnostics["page_errors"].append(
                        _mask_secret_values(str(err)[:300], secret_map)
                    )

            page.on("console", _on_console)
            page.on("pageerror", _on_pageerror)

            # Ensure flow starts on base_url + start_path if the first step isn't navigate.
            if ordered_steps and ordered_steps[0].step_type != FlowStepType.NAVIGATE:
                start_url = _resolve_target_url(base_url, None, start_path)
                allowed, reason = is_request_url_allowed(
                    start_url, allow_private=allow_private_targets
                )
                if not allowed:
                    raise ValueError(
                        f"Start URL blocked by SSRF guard: {reason or 'disallowed target'}"
                    )
                page.goto(start_url, wait_until="domcontentloaded")

            for idx, step in enumerate(ordered_steps):
                if time.monotonic() > deadline:
                    elapsed_ms = int((time.monotonic() - run_start) * 1000)
                    msg = f"Flow exceeded total timeout of {total_timeout_ms}ms."
                    _emit(
                        StepUpdateEvent(
                            step_order=step.step_order,
                            step_name=step.name,
                            step_type=step.step_type,
                            status=FlowStepStatus.FAILED,
                            duration_ms=0,
                            error_message=msg,
                            page_url=strip_url_secrets(str(page.url)),
                        )
                    )
                    for skipped in ordered_steps[idx + 1 :]:
                        _emit(
                            StepUpdateEvent(
                                step_order=skipped.step_order,
                                step_name=skipped.name,
                                step_type=skipped.step_type,
                                status=FlowStepStatus.SKIPPED,
                            )
                        )
                    diagnostics["blocked_requests"] = blocked_events[:10]
                    return FlowExecutionResult(
                        status=FlowRunStatus.FAILED,
                        duration_ms=elapsed_ms,
                        completed_steps=completed_steps,
                        total_steps=total_steps,
                        failed_step_order=step.step_order,
                        failed_step_name=step.name,
                        error_message=msg,
                        diagnostics=diagnostics,
                    )

                step_start = time.monotonic()
                _emit(
                    StepUpdateEvent(
                        step_order=step.step_order,
                        step_name=step.name,
                        step_type=step.step_type,
                        status=FlowStepStatus.RUNNING,
                        page_url=strip_url_secrets(str(page.url)),
                    )
                )

                try:
                    _execute_single_step(
                        page,
                        step,
                        base_url=base_url,
                        start_path=start_path,
                        secrets=secret_map,
                        allow_private=allow_private_targets,
                    )
                    step_ms = int((time.monotonic() - step_start) * 1000)
                    completed_steps += 1
                    _emit(
                        StepUpdateEvent(
                            step_order=step.step_order,
                            step_name=step.name,
                            step_type=step.step_type,
                            status=FlowStepStatus.PASSED,
                            duration_ms=step_ms,
                            page_url=strip_url_secrets(str(page.url)),
                        )
                    )
                except Exception as exc:
                    step_ms = int((time.monotonic() - step_start) * 1000)
                    safe_err = _mask_secret_values(str(exc)[:600], secret_map)
                    safe_url = strip_url_secrets(str(page.url))
                    _emit(
                        StepUpdateEvent(
                            step_order=step.step_order,
                            step_name=step.name,
                            step_type=step.step_type,
                            status=FlowStepStatus.FAILED,
                            duration_ms=step_ms,
                            error_message=safe_err,
                            page_url=safe_url,
                        )
                    )
                    for skipped in ordered_steps[idx + 1 :]:
                        _emit(
                            StepUpdateEvent(
                                step_order=skipped.step_order,
                                step_name=skipped.name,
                                step_type=skipped.step_type,
                                status=FlowStepStatus.SKIPPED,
                            )
                        )
                    diagnostics["blocked_requests"] = blocked_events[:10]
                    return FlowExecutionResult(
                        status=FlowRunStatus.FAILED,
                        duration_ms=int((time.monotonic() - run_start) * 1000),
                        completed_steps=completed_steps,
                        total_steps=total_steps,
                        failed_step_order=step.step_order,
                        failed_step_name=step.name,
                        error_message=safe_err,
                        diagnostics=diagnostics,
                    )

            diagnostics["blocked_requests"] = blocked_events[:10]
            return FlowExecutionResult(
                status=FlowRunStatus.PASSED,
                duration_ms=int((time.monotonic() - run_start) * 1000),
                completed_steps=completed_steps,
                total_steps=total_steps,
                diagnostics=diagnostics,
            )

    except BrowserUnavailableError as exc:
        safe_err = _mask_secret_values(str(exc)[:600], secret_map)
        return FlowExecutionResult(
            status=FlowRunStatus.ERROR,
            duration_ms=int((time.monotonic() - run_start) * 1000),
            completed_steps=completed_steps,
            total_steps=total_steps,
            error_message=safe_err,
            diagnostics=diagnostics,
        )
    except Exception as exc:
        safe_err = _mask_secret_values(str(exc)[:600], secret_map)
        return FlowExecutionResult(
            status=FlowRunStatus.ERROR,
            duration_ms=int((time.monotonic() - run_start) * 1000),
            completed_steps=completed_steps,
            total_steps=total_steps,
            error_message=safe_err,
            diagnostics=diagnostics,
        )
