"""Non-blocking, secret-redacted AI failure analysis for User Flow Monitoring."""

from __future__ import annotations

from typing import Any

import structlog
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.core.redaction import redact_text, strip_url_secrets
from app.modules.ai.providers.base import Message, get_llm_provider

logger = structlog.get_logger(__name__)

_SYSTEM_PROMPT = (
    "You are a senior QA and full-stack debugging engineer inside StackWatch. "
    "Analyze the redacted browser flow failure diagnostics and return a concise JSON response. "
    "Clearly distinguish the confirmed error observed from possible hypotheses. "
    "Never invent secrets, credentials, or URLs not present in the evidence."
)


class FlowFailureAnalysis(BaseModel):
    """Structured AI explanation stored on failed UserFlowExecution records."""

    summary: str = Field(..., description="Short 1-2 sentence explanation for the user.")
    confirmed_error: str = Field(..., description="Factual error directly observed in the failed step.")
    possible_causes: list[str] = Field(default_factory=list, description="Hypotheses to investigate.")
    debugging_steps: list[str] = Field(default_factory=list, description="Concrete next steps.")
    suggested_fix: str = Field(..., description="Likely fix recommendation.")


def build_safe_diagnostic_prompt(
    *,
    flow_name: str,
    base_url: str,
    failed_step_name: str | None,
    failed_step_order: int | None,
    error_message: str | None,
    diagnostics: dict[str, Any] | None,
) -> str:
    """Build a strictly redacted prompt containing NO secrets, tokens, cookies, or query params."""
    diag = diagnostics or {}
    console_errors = [redact_text(str(x)[:200]) for x in (diag.get("console_errors") or [])[:5]]
    page_errors = [redact_text(str(x)[:200]) for x in (diag.get("page_errors") or [])[:5]]
    blocked = [redact_text(str(x)[:200]) for x in (diag.get("blocked_requests") or [])[:5]]

    lines = [
        f"Flow: {redact_text(flow_name)}",
        f"Base URL: {strip_url_secrets(base_url)}",
        f"Failed step: #{failed_step_order or '?'} {redact_text(failed_step_name or 'Unknown')}",
        f"Observed error: {redact_text((error_message or 'Unknown error')[:500])}",
    ]
    if page_errors:
        lines.append("Page errors:\n- " + "\n- ".join(page_errors))
    if console_errors:
        lines.append("Console errors:\n- " + "\n- ".join(console_errors))
    if blocked:
        lines.append("Blocked unsafe requests:\n- " + "\n- ".join(blocked))
    return "\n".join(lines)


def analyze_flow_failure(
    *,
    flow_name: str,
    base_url: str,
    failed_step_name: str | None,
    failed_step_order: int | None,
    error_message: str | None,
    diagnostics: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Generate a redacted AI failure explanation when an LLM provider is enabled.

    Returns a JSON-serializable dict matching ``FlowFailureAnalysis`` or ``None``
    when AI is disabled or fails (never raises).
    """
    settings = get_settings()
    if not settings.ai_enabled:
        return None

    prompt = build_safe_diagnostic_prompt(
        flow_name=flow_name,
        base_url=base_url,
        failed_step_name=failed_step_name,
        failed_step_order=failed_step_order,
        error_message=error_message,
        diagnostics=diagnostics,
    )

    try:
        provider = get_llm_provider(settings)
        llm_result = provider.generate_structured(
            system=_SYSTEM_PROMPT,
            messages=[Message(role="user", content=prompt)],
            schema=FlowFailureAnalysis,
            max_output_tokens=800,
            timeout_s=min(float(settings.llm_timeout_seconds), 20.0),
        )
        return llm_result.parsed.model_dump()
    except Exception as exc:
        logger.warning("user_flow.ai_analysis_failed", error=redact_text(str(exc)))
        return None
