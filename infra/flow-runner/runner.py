"""Zero-secret public GitHub Actions runner for StackWatch User Flow Monitoring.

This script lives in a separate lightweight PUBLIC repository so it gets
unlimited free GitHub Actions minutes with 7 GB RAM — keeping StackWatch's
Render free-tier API at 0 MB extra RAM overhead.

No flow URLs, test credentials, or secret values are ever printed to logs.
"""

from __future__ import annotations

import os
import re
import sys
import time
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx
from playwright.sync_api import sync_playwright

SECRET_RE = re.compile(r"\{\{\s*secret\.([A-Z][A-Z0-9_]{1,47})\s*\}\}")
BLOCKED_ASSETS = frozenset({"image", "media", "font"})


def safe_url(url: str) -> str:
    try:
        parts = urlsplit(url)
        return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
    except Exception:
        return ""


def substitute(raw: str | None, secrets: dict[str, str]) -> str:
    if not raw:
        return ""

    def _rep(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in secrets:
            raise ValueError(f"Secret '{key}' is not configured.")
        return secrets[key]

    return SECRET_RE.sub(_rep, raw)


def mask_secrets(text: str, secrets: dict[str, str]) -> str:
    out = text
    for val in secrets.values():
        if val and len(val) >= 3:
            out = out.replace(val, "[REDACTED]")
    return out[:600]


def post_progress(
    client: httpx.Client,
    callback_url: str,
    headers: dict[str, str],
    payload: dict[str, Any],
) -> None:
    try:
        resp = client.post(callback_url, json=payload, headers=headers, timeout=10.0)
        if resp.status_code >= 400:
            step_info = f"step={payload.get('step_order')}" if payload.get("step_order") else f"run={payload.get('run_status')}"
            print(f"[runner] progress callback rejected ({step_info}): HTTP {resp.status_code}", flush=True)
    except Exception as exc:
        print(f"[runner] progress callback failed: {type(exc).__name__}", flush=True)


HTML_TAGS = frozenset(
    {
        "a", "article", "aside", "body", "button", "div", "footer", "form",
        "h1", "h2", "h3", "h4", "h5", "h6", "header", "img", "input", "label",
        "li", "main", "nav", "ol", "p", "section", "select", "span", "svg",
        "table", "tbody", "td", "textarea", "th", "thead", "tr", "ul",
    }
)


def normalize_selector(raw: str) -> str:
    sel = raw.strip()
    if not sel:
        return sel
    if sel.startswith("text="):
        return sel if "visible=" in sel else f"{sel} >> visible=true"
    if sel.lower() in HTML_TAGS:
        return sel
    css_markers = ("#", ".", "[", "]", "=", ">", ":", "(", ")", "/", "@", "*")
    if not any(ch in sel for ch in css_markers):
        return f"text={sel} >> visible=true"
    return sel


def run_step(page: Any, step: dict[str, Any], base_url: str, start_path: str, secrets: dict[str, str]) -> None:
    st = step["step_type"]
    timeout = int(step.get("timeout_ms") or 10_000)
    selector = step.get("selector") or ""
    value = step.get("value")
    expected = step.get("expected_value")
    config = step.get("config") or {}

    if st == "navigate":
        raw_val = substitute(value, secrets) if value else ""
        target = (
            raw_val
            if raw_val.startswith(("http://", "https://"))
            else urljoin(base_url.rstrip("/") + "/", (raw_val or start_path).lstrip("/"))
        )
        resp = page.goto(target, wait_until="domcontentloaded", timeout=timeout)
        if resp is not None and resp.status >= 400:
            raise AssertionError(f"HTTP {resp.status} for {safe_url(target)}")
    elif st == "click":
        page.locator(normalize_selector(selector)).first.click(timeout=timeout)
    elif st == "enter_text":
        page.locator(normalize_selector(selector)).first.fill(substitute(value, secrets), timeout=timeout)
    elif st == "select_option":
        page.locator(normalize_selector(selector)).first.select_option(substitute(value, secrets), timeout=timeout)
    elif st == "wait_for_element":
        state = str(config.get("state") or "visible")
        page.locator(normalize_selector(selector)).first.wait_for(state=state, timeout=timeout)
    elif st == "verify_element_exists":
        page.locator(normalize_selector(selector)).first.wait_for(state="visible", timeout=timeout)
    elif st == "verify_text":
        exp = substitute(expected, secrets)
        mode = str(config.get("match_mode") or "contains").lower()
        target_locator = (
            page.locator(normalize_selector(selector)).first
            if selector
            else page.locator("body")
        )
        deadline = time.monotonic() + (timeout / 1000.0)
        while True:
            try:
                actual = target_locator.inner_text(timeout=min(timeout, 2_000))
            except Exception:
                actual = ""
            ok = actual.strip() == exp.strip() if mode == "equals" else exp.lower() in actual.lower()
            if ok:
                return
            if time.monotonic() >= deadline:
                if mode == "equals":
                    raise AssertionError(f"Expected exact text '{exp}'.")
                raise AssertionError(f"Expected text '{exp}' not found.")
            time.sleep(0.25)
    elif st == "verify_url":
        exp = substitute(expected, secrets)
        mode = str(config.get("match_mode") or "contains").lower()
        deadline = time.monotonic() + (timeout / 1000.0)
        while True:
            cur = str(page.url)
            ok = cur == exp if mode == "equals" else (cur.startswith(exp) if mode == "starts_with" else exp in cur)
            if ok:
                return
            if time.monotonic() >= deadline:
                raise AssertionError(f"URL check failed ({mode}): expected '{exp}', got '{safe_url(cur)}'.")
            time.sleep(0.25)
    elif st == "verify_page_loaded":
        page.wait_for_load_state("domcontentloaded", timeout=timeout)
        if expected:
            exp_title = substitute(expected, secrets)
            if exp_title.lower() not in str(page.title() or "").lower():
                raise AssertionError(f"Page title does not contain '{exp_title}'.")
    else:
        raise ValueError(f"Unsupported step type: {st}")


def main() -> int:
    execution_id = os.environ["EXECUTION_ID"].strip()
    api_base = os.environ["API_BASE_URL"].rstrip("/")
    token = os.environ["RUNNER_TOKEN"].strip()

    headers = {"X-Flow-Runner-Token": token}
    payload_url = f"{api_base}/api/v1/flows/runner/executions/{execution_id}/payload"
    callback_url = f"{api_base}/api/v1/flows/runner/executions/{execution_id}/progress"

    run_start = time.monotonic()
    diagnostics: dict[str, list[str]] = {"console_errors": [], "page_errors": [], "blocked_requests": []}

    with httpx.Client() as client:
        resp = client.get(payload_url, headers=headers, timeout=15.0)
        if resp.status_code != 200:
            post_progress(
                client,
                callback_url,
                headers,
                {
                    "run_status": "error",
                    "run_error": f"Runner failed to fetch flow payload (HTTP {resp.status_code}).",
                    "run_duration_ms": int((time.monotonic() - run_start) * 1000),
                },
            )
            return 1

        data = resp.json()
        base_url = data["base_url"]
        start_path = data.get("start_path") or "/"
        steps = sorted(data.get("steps") or [], key=lambda s: s["step_order"])
        secrets: dict[str, str] = data.get("secrets") or {}
        block_assets = bool(data.get("block_heavy_assets", True))
        total_timeout_ms = int(data.get("timeout_ms") or 60_000)
        deadline = run_start + (total_timeout_ms / 1000.0)

        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(
                    headless=True,
                    args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
                )
                try:
                    context = browser.new_context(
                        viewport={"width": 1280, "height": 720},
                        accept_downloads=False,
                        service_workers="block",
                    )
                    if block_assets:
                        context.route(
                            "**/*",
                            lambda route: route.abort()
                            if route.request.resource_type in BLOCKED_ASSETS
                            else route.continue_(),
                        )
                    page = context.new_page()
                    page.on(
                        "console",
                        lambda msg: diagnostics["console_errors"].append(mask_secrets(str(msg.text), secrets))
                        if (
                            msg.type == "error"
                            and len(diagnostics["console_errors"]) < 10
                            and not (block_assets and "net::ERR_FAILED" in str(msg.text))
                        )
                        else None,
                    )
                    page.on(
                        "pageerror",
                        lambda err: diagnostics["page_errors"].append(mask_secrets(str(err), secrets))
                        if len(diagnostics["page_errors"]) < 10
                        else None,
                    )

                    if steps and steps[0]["step_type"] != "navigate":
                        page.goto(urljoin(base_url.rstrip("/") + "/", start_path.lstrip("/")), wait_until="domcontentloaded")

                    for idx, step in enumerate(steps):
                        order = step["step_order"]
                        if time.monotonic() > deadline:
                            msg = f"Flow exceeded total timeout of {total_timeout_ms}ms."
                            post_progress(
                                client,
                                callback_url,
                                headers,
                                {
                                    "step_order": order,
                                    "step_status": "failed",
                                    "step_duration_ms": 0,
                                    "step_error": msg,
                                    "run_status": "failed",
                                    "run_error": msg,
                                    "run_duration_ms": int((time.monotonic() - run_start) * 1000),
                                    "diagnostics": diagnostics,
                                },
                            )
                            return 0

                        post_progress(
                            client,
                            callback_url,
                            headers,
                            {"step_order": order, "step_status": "running", "page_url": safe_url(page.url)},
                        )
                        t0 = time.monotonic()
                        try:
                            run_step(page, step, base_url, start_path, secrets)
                            post_progress(
                                client,
                                callback_url,
                                headers,
                                {
                                    "step_order": order,
                                    "step_status": "passed",
                                    "step_duration_ms": int((time.monotonic() - t0) * 1000),
                                    "page_url": safe_url(page.url),
                                },
                            )
                        except Exception as exc:
                            err_msg = mask_secrets(str(exc), secrets)
                            post_progress(
                                client,
                                callback_url,
                                headers,
                                {
                                    "step_order": order,
                                    "step_status": "failed",
                                    "step_duration_ms": int((time.monotonic() - t0) * 1000),
                                    "step_error": err_msg,
                                    "page_url": safe_url(page.url),
                                },
                            )
                            for skipped in steps[idx + 1 :]:
                                post_progress(
                                    client,
                                    callback_url,
                                    headers,
                                    {"step_order": skipped["step_order"], "step_status": "skipped"},
                                )
                            post_progress(
                                client,
                                callback_url,
                                headers,
                                {
                                    "run_status": "failed",
                                    "run_error": err_msg,
                                    "run_duration_ms": int((time.monotonic() - run_start) * 1000),
                                    "diagnostics": diagnostics,
                                },
                            )
                            return 0

                    post_progress(
                        client,
                        callback_url,
                        headers,
                        {
                            "run_status": "passed",
                            "run_duration_ms": int((time.monotonic() - run_start) * 1000),
                            "diagnostics": diagnostics,
                        },
                    )
                    return 0
                finally:
                    browser.close()
        except Exception as exc:
            post_progress(
                client,
                callback_url,
                headers,
                {
                    "run_status": "error",
                    "run_error": mask_secrets(str(exc), secrets),
                    "run_duration_ms": int((time.monotonic() - run_start) * 1000),
                    "diagnostics": diagnostics,
                },
            )
            return 1


if __name__ == "__main__":
    sys.exit(main())
