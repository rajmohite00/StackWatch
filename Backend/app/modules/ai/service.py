"""AI root cause analysis orchestration, validation, feedback, and report rendering."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

import structlog
from redis import Redis
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import after_commit
from app.core.errors import ConflictError, ExternalServiceError, ForbiddenError, RateLimitedError
from app.core.time import format_iso_utc, utcnow
from app.modules.ai import queries as ai_queries
from app.modules.ai.enums import AnalysisTrigger, JobStatus
from app.modules.ai.evidence import build_evidence_bundle
from app.modules.ai.models import AiAnalysis, AiFeedback
from app.modules.ai.prompts.root_cause_v1 import PROMPT_VERSION, SYSTEM_PROMPT, build_user_prompt
from app.modules.ai.providers.base import (
    LLMInvalidOutputError,
    LLMProvider,
    LLMProviderNonRetryableError,
    Message,
    get_llm_provider,
)
from app.modules.ai.schemas import (
    AnalysisFeedbackCreate,
    AnalysisFeedbackRead,
    AnalysisRead,
    EvidenceItem,
    IncidentReportImpact,
    IncidentReportJson,
    IncidentReportTimelineEntry,
    RootCauseAnalysis,
)
from app.modules.ai.validation import validate_and_sanitize_analysis
from app.modules.audit import service as audit_service
from app.modules.audit.enums import ActorType
from app.modules.audit.schemas import AuditRequestContext
from app.modules.comparisons import service as comparisons_service
from app.modules.github import service as github_service
from app.modules.github.enums import CodeAccessScope
from app.modules.incidents import queries as incident_queries
from app.modules.incidents import service as incidents_service
from app.modules.incidents.models import Incident, IncidentEvent
from app.modules.monitors.models import Monitor
from app.modules.organizations import queries as org_queries
from app.modules.organizations.enums import MembershipRole
from app.modules.projects.models import Project
from app.modules.users.models import User
from app.workers.celery_app import celery_app

logger = structlog.get_logger(__name__)

REPORT_DISCLAIMER = "AI-generated sections may be incomplete or wrong; verify before acting."


def _utc_day_bounds(now: datetime) -> tuple[datetime, int]:
    day_start = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    next_midnight = day_start + timedelta(days=1)
    seconds_until_reset = max(1, int((next_midnight - now).total_seconds()))
    return day_start, seconds_until_reset


def _format_duration_hm(seconds: int) -> str:
    mins = max(0, seconds) // 60
    hours, rem_mins = divmod(mins, 60)
    if hours > 0:
        return f"{hours}h {rem_mins}m"
    return f"{rem_mins}m"


def to_analysis_read(
    analysis: AiAnalysis,
    *,
    role: MembershipRole,
    feedback: AiFeedback | None = None,
) -> AnalysisRead:
    """Serialize AiAnalysis ORM row into AnalysisRead, masking source excerpts for viewers."""
    raw_evidence = analysis.evidence or []
    evidence_items: list[EvidenceItem] = []
    for raw in raw_evidence:
        if not isinstance(raw, dict):
            continue
        item = EvidenceItem.model_validate(raw)
        if role == MembershipRole.VIEWER and item.kind == "source_file":
            item = EvidenceItem(
                id=item.id,
                kind=item.kind,
                title=item.title,
                data={"redacted_for_role": "viewer"},
                source_ref=item.source_ref,
            )
        evidence_items.append(item)

    parsed_result = (
        RootCauseAnalysis.model_validate(analysis.result) if analysis.result is not None else None
    )
    fb_read = (
        AnalysisFeedbackRead(
            id=feedback.id,
            rating=feedback.rating,
            comment=feedback.comment,
            created_at=feedback.created_at,
        )
        if feedback is not None
        else None
    )

    return AnalysisRead(
        id=analysis.id,
        incident_id=analysis.incident_id,
        status=analysis.status,
        trigger=analysis.trigger,
        used_source_code=analysis.used_source_code,
        provider=analysis.provider,
        model=analysis.model,
        prompt_version=analysis.prompt_version,
        result=parsed_result,
        evidence=evidence_items,
        validation_warnings=list(analysis.validation_warnings or []),
        error_code=analysis.error_code,
        input_tokens=analysis.input_tokens,
        output_tokens=analysis.output_tokens,
        created_at=analysis.created_at,
        completed_at=analysis.completed_at,
        my_feedback=fb_read,
    )


def request_analysis(
    db: Session,
    *,
    incident: Incident,
    user: User | None,
    use_source_code: bool = False,
    trigger: AnalysisTrigger = AnalysisTrigger.MANUAL,
    request_ctx: AuditRequestContext | None = None,
) -> AiAnalysis | None:
    """Validate flags/limits, insert a queued AiAnalysis, and enqueue background execution."""
    settings = get_settings()
    if not settings.ai_enabled:
        if trigger == AnalysisTrigger.MANUAL:
            raise ForbiddenError(
                code="ai_disabled",
                message="AI analysis is not configured for this StackWatch instance.",
            )
        return None

    project = db.get(Project, incident.project_id)
    if project is None or not project.ai_enabled:
        if trigger == AnalysisTrigger.MANUAL:
            raise ForbiddenError(
                code="ai_disabled",
                message="AI analysis is disabled for this project.",
            )
        return None

    if use_source_code:
        grant_ctx = github_service.get_active_code_access_context(
            db,
            project_id=incident.project_id,
            min_scope=CodeAccessScope.READ,
        )
        if grant_ctx is None:
            raise ForbiddenError(
                code="code_access_required",
                message=(
                    "An active source code access grant on a Code Access App repository "
                    "is required to include source files."
                ),
            )

    now = utcnow()
    day_start, retry_after = _utc_day_bounds(now)
    daily_limit = org_queries.get_org_resource_limit(
        db,
        organization_id=incident.organization_id,
        limit_key="ai_analyses_per_day",
        default_value=settings.ai_daily_analysis_limit_per_org,
    )
    used_today = ai_queries.count_org_analyses_since(
        db, organization_id=incident.organization_id, since=day_start
    )
    if used_today >= daily_limit:
        if trigger == AnalysisTrigger.MANUAL:
            raise RateLimitedError(
                retry_after=retry_after,
                code="daily_limit_reached",
                message=(
                    f"Daily AI analysis limit reached ({daily_limit}/{daily_limit}). "
                    "Resets at 00:00 UTC."
                ),
            )
        db.add(
            IncidentEvent(
                incident_id=incident.id,
                kind="analysis_skipped_limit",
                actor_user_id=None,
                data={"daily_limit": daily_limit},
                created_at=now,
            )
        )
        db.flush()
        return None

    analysis = AiAnalysis(
        organization_id=incident.organization_id,
        incident_id=incident.id,
        status=JobStatus.QUEUED,
        trigger=trigger,
        requested_by_user_id=user.id if user else None,
        used_source_code=use_source_code,
        provider=settings.llm_provider.strip().lower(),
        model=settings.llm_model.strip() or None,
        prompt_version=PROMPT_VERSION,
    )
    db.add(analysis)
    db.flush()

    if trigger == AnalysisTrigger.MANUAL and user is not None:
        audit_service.record(
            db,
            organization_id=incident.organization_id,
            actor_type=ActorType.USER,
            actor_user_id=user.id,
            action="analysis.requested",
            target_type="ai_analysis",
            target_id=str(analysis.id),
            metadata={"incident_id": str(incident.id), "use_source_code": use_source_code},
            request_ctx=request_ctx,
        )

    analysis_id_str = str(analysis.id)

    def _enqueue() -> None:
        celery_app.send_task("ai.run_analysis", args=[analysis_id_str], queue="analysis")

    after_commit(db, _enqueue)
    return analysis


def mark_analysis_failed(
    db: Session,
    *,
    analysis_id: UUID,
    error_code: str,
) -> AiAnalysis | None:
    """Persist a terminal failure status on an analysis row."""
    analysis = db.get(AiAnalysis, analysis_id)
    if analysis is None:
        return None
    analysis.status = JobStatus.FAILED
    analysis.error_code = error_code[:60]
    analysis.completed_at = utcnow()
    db.flush()
    return analysis


def run_analysis(
    db: Session,
    *,
    analysis_id: UUID,
    provider_override: LLMProvider | None = None,
    redis_client: Redis | None = None,
) -> AiAnalysis:
    """Execute evidence collection, LLM structured generation (+1 repair), and validation."""
    analysis = db.get(AiAnalysis, analysis_id)
    if analysis is None:
        raise ValueError(f"AiAnalysis {analysis_id} not found.")

    incident = db.get(Incident, analysis.incident_id)
    if incident is None:
        analysis.status = JobStatus.FAILED
        analysis.error_code = "incident_missing"
        analysis.completed_at = utcnow()
        db.flush()
        return analysis

    settings = get_settings()
    if provider_override is None and not settings.ai_enabled:
        analysis.status = JobStatus.FAILED
        analysis.error_code = "ai_disabled"
        analysis.completed_at = utcnow()
        db.flush()
        return analysis

    analysis.status = JobStatus.RUNNING
    analysis.started_at = utcnow()
    db.flush()

    bundle = build_evidence_bundle(
        db,
        incident_id=incident.id,
        use_source_code=analysis.used_source_code,
        redis_client=redis_client,
    )
    analysis.evidence = [item.model_dump(mode="json") for item in bundle.items]
    db.flush()

    try:
        provider = provider_override or get_llm_provider(settings)
    except LLMProviderNonRetryableError as exc:
        analysis.status = JobStatus.FAILED
        analysis.error_code = exc.error_code
        analysis.completed_at = utcnow()
        db.flush()
        return analysis

    analysis.provider = provider.name
    analysis.model = provider.model_name

    user_prompt = build_user_prompt(incident_title=incident.title, bundle=bundle)
    messages: list[Message] = [Message(role="user", content=user_prompt)]
    total_in = 0
    total_out = 0

    llm_result = None
    for attempt in range(2):
        try:
            llm_result = provider.generate_structured(
                system=SYSTEM_PROMPT,
                messages=messages,
                schema=RootCauseAnalysis,
                max_output_tokens=settings.llm_max_output_tokens,
                timeout_s=float(settings.llm_timeout_seconds),
            )
            total_in += llm_result.input_tokens
            total_out += llm_result.output_tokens
            break
        except LLMInvalidOutputError as exc:
            if attempt == 0:
                messages.append(
                    Message(
                        role="assistant",
                        content=exc.raw_text or "{}",
                    )
                )
                messages.append(
                    Message(
                        role="user",
                        content=(
                            "Your previous output failed JSON/schema validation with error: "
                            f"{str(exc)[:500]}. "
                            "Return ONLY corrected JSON matching RootCauseAnalysis."
                        ),
                    )
                )
                continue
            analysis.status = JobStatus.FAILED
            analysis.error_code = "invalid_output"
            analysis.input_tokens = total_in or None
            analysis.output_tokens = total_out or None
            analysis.completed_at = utcnow()
            db.flush()
            return analysis
        except LLMProviderNonRetryableError as exc:
            analysis.status = JobStatus.FAILED
            analysis.error_code = exc.error_code
            analysis.completed_at = utcnow()
            db.flush()
            return analysis
        except ExternalServiceError:
            raise

    if llm_result is None:
        raise RuntimeError("LLM call completed without a result.")
    outcome = validate_and_sanitize_analysis(llm_result.parsed, bundle)
    analysis.input_tokens = total_in
    analysis.output_tokens = total_out
    analysis.validation_warnings = outcome.warnings

    if outcome.analysis is None:
        analysis.status = JobStatus.FAILED
        analysis.error_code = outcome.error_code or "no_supported_hypotheses"
        analysis.completed_at = utcnow()
        db.flush()
        return analysis

    completed_at = utcnow()
    analysis.status = JobStatus.COMPLETED
    analysis.result = outcome.analysis.model_dump(mode="json")
    analysis.error_code = None
    analysis.completed_at = completed_at

    db.add(
        IncidentEvent(
            incident_id=incident.id,
            kind="analysis_completed",
            actor_user_id=None,
            data={
                "analysis_id": str(analysis.id),
                "trigger": analysis.trigger.value,
                "provider": provider.name,
                "model": provider.model_name,
            },
            created_at=completed_at,
        )
    )
    db.flush()

    monitor = db.get(Monitor, incident.monitor_id) if incident.monitor_id else None
    incidents_service.schedule_incident_notification(
        db,
        incident=incident,
        event_type="analysis.completed",
        dedup_key=f"analysis.completed:{analysis.id}",
        monitor_name=monitor.name if monitor else "Project",
        summary_override=outcome.analysis.summary,
    )
    return analysis


def submit_feedback(
    db: Session,
    *,
    analysis: AiAnalysis,
    user: User,
    data: AnalysisFeedbackCreate,
) -> AiFeedback:
    """Create or update a user's helpfulness feedback for an analysis."""
    existing = db.scalar(
        select(AiFeedback).where(
            AiFeedback.analysis_id == analysis.id,
            AiFeedback.user_id == user.id,
        )
    )
    if existing is not None:
        existing.rating = data.rating
        existing.comment = data.comment
        db.flush()
        return existing

    fb = AiFeedback(
        analysis_id=analysis.id,
        user_id=user.id,
        rating=data.rating,
        comment=data.comment,
        created_at=utcnow(),
    )
    db.add(fb)
    db.flush()
    return fb


def _format_event_summary(ev_kind: str, data: dict[str, object]) -> str:
    if isinstance(data.get("note"), str) and data["note"]:
        return str(data["note"])
    if isinstance(data.get("reason"), str) and data["reason"]:
        return str(data["reason"])
    if ev_kind == "opened":
        return "Incident opened after threshold condition triggered."
    if ev_kind == "acknowledged":
        return "Incident acknowledged."
    if ev_kind == "resolved":
        mode = data.get("resolution")
        return "Incident auto-resolved after recovery." if mode == "auto" else "Incident resolved."
    if ev_kind == "analysis_completed":
        return "AI root cause analysis completed."
    if ev_kind == "deployment_correlated":
        return "Linked correlated recent deployment."
    return ev_kind.replace("_", " ").capitalize()


def build_incident_report(
    db: Session,
    *,
    incident: Incident,
    role: MembershipRole,
) -> tuple[IncidentReportJson, str]:
    """Deterministically build structured JSON and Markdown report from DB + latest analysis."""
    latest = ai_queries.get_latest_completed_analysis(db, incident_id=incident.id)
    if latest is None or latest.result is None:
        raise ConflictError(
            code="conflict",
            message="Incident report requires a completed AI analysis.",
        )

    parsed_result = RootCauseAnalysis.model_validate(latest.result)
    analysis_read = to_analysis_read(latest, role=role)
    project = db.get(Project, incident.project_id)
    monitor = db.get(Monitor, incident.monitor_id) if incident.monitor_id else None

    end_time = incident.resolved_at or utcnow()
    duration_seconds = max(0, int((end_time - incident.opened_at).total_seconds()))

    total_checks = 0
    failed_checks = 0
    uptime_pct: float | None = None
    error_rate: float | None = None
    if monitor is not None:
        stats = comparisons_service.compute_window_stats(
            db,
            monitor_id=monitor.id,
            start=incident.opened_at,
            end=end_time,
        )
        total_checks = stats.samples
        failed_checks = stats.failed_count
        uptime_pct = stats.uptime_pct
        error_rate = stats.error_rate

    events = incident_queries.list_incident_events(db, incident_id=incident.id)
    actor_ids = {ev.actor_user_id for ev in events if ev.actor_user_id}
    actor_names: dict[UUID, str] = {}
    if actor_ids:
        for uid, fname in db.execute(
            select(User.id, User.full_name).where(User.id.in_(actor_ids))
        ).all():
            actor_names[uid] = fname

    timeline_entries = [
        IncidentReportTimelineEntry(
            timestamp=ev.created_at,
            kind=ev.kind,
            actor_name=actor_names.get(ev.actor_user_id) if ev.actor_user_id else None,
            summary=_format_event_summary(ev.kind, dict(ev.data or {})),
        )
        for ev in events
    ]
    action_entries = [
        entry for entry in timeline_entries if entry.kind in ("acknowledged", "resolved", "note")
    ]

    generated_at = utcnow()
    report_json = IncidentReportJson(
        incident_id=incident.id,
        title=incident.title,
        project_name=project.name if project else "Unknown project",
        monitor_name=monitor.name if monitor else None,
        severity=incident.severity.value,
        status=incident.status.value,
        opened_at=incident.opened_at,
        acknowledged_at=incident.acknowledged_at,
        resolved_at=incident.resolved_at,
        duration_seconds=duration_seconds,
        analysis_id=latest.id,
        ai_summary=parsed_result.summary,
        impact=IncidentReportImpact(
            ai_impact_summary=parsed_result.impact,
            total_checks=total_checks,
            failed_checks=failed_checks,
            uptime_pct=uptime_pct,
            error_rate=error_rate,
        ),
        timeline=timeline_entries,
        possible_causes=parsed_result.hypotheses,
        deployment_correlation=parsed_result.deployment_correlation,
        actions_taken=action_entries,
        recommended_follow_ups=parsed_result.recommended_actions,
        missing_evidence=parsed_result.missing_evidence,
        evidence=analysis_read.evidence,
        generated_at=generated_at,
        disclaimer=REPORT_DISCLAIMER,
    )

    md_lines: list[str] = [
        f"# Incident report: {report_json.title}",
        "",
        (
            f"- **Project:** {report_json.project_name} · "
            f"**Monitor:** {report_json.monitor_name or 'N/A'} · "
            f"**Severity:** {report_json.severity} · **Status:** {report_json.status}"
        ),
        (
            f"- **Opened:** {format_iso_utc(report_json.opened_at)} · "
            "**Acknowledged:** "
            f"{format_iso_utc(report_json.acknowledged_at) if report_json.acknowledged_at else '—'}"
            " · **Resolved:** "
            f"{format_iso_utc(report_json.resolved_at) if report_json.resolved_at else '—'} · "
            f"**Duration:** {_format_duration_hm(report_json.duration_seconds)}"
        ),
        "",
        "## Summary *(AI-generated)*",
        "",
        report_json.ai_summary,
        "",
        "## Impact",
        "",
        report_json.impact.ai_impact_summary,
        "",
        (
            f"- Measured checks during incident: **{total_checks}** total, "
            f"**{failed_checks}** failed"
            + (f", uptime **{uptime_pct:.2f}%**" if uptime_pct is not None else "")
        ),
        "",
        "## Timeline",
        "",
    ]
    for entry in timeline_entries:
        who = f" ({entry.actor_name})" if entry.actor_name else ""
        ts_str = format_iso_utc(entry.timestamp)
        md_lines.append(f"- `{ts_str}` **{entry.kind}**{who}: {entry.summary}")

    md_lines.extend(["", "## Possible causes *(AI-generated)*", ""])
    for idx, hyp in enumerate(report_json.possible_causes, start=1):
        cites = ", ".join(hyp.evidence_ids)
        md_lines.append(
            f"{idx}. **{hyp.title}** (`{hyp.confidence.value}` confidence · cited: {cites})"
        )
        md_lines.append(f"   {hyp.explanation}")

    md_lines.extend(["", "## Deployment correlation", ""])
    md_lines.append(
        f"- **Assessment:** `{report_json.deployment_correlation.assessment}` — "
        f"{report_json.deployment_correlation.reasoning}"
    )

    md_lines.extend(["", "## Actions taken", ""])
    if action_entries:
        for entry in action_entries:
            who = f" ({entry.actor_name})" if entry.actor_name else ""
            ts_str = format_iso_utc(entry.timestamp)
            md_lines.append(f"- `{ts_str}` **{entry.kind}**{who}: {entry.summary}")
    else:
        md_lines.append("- No manual actions or notes recorded.")

    md_lines.extend(["", "## Recommended follow-ups *(AI-generated)*", ""])
    if report_json.recommended_follow_ups:
        for act in report_json.recommended_follow_ups:
            ev_list = ", ".join(act.evidence_ids)
            md_lines.append(f"- **[{act.priority}] {act.title}** ({ev_list}): {act.description}")
    else:
        md_lines.append("- None recorded.")

    md_lines.extend(["", "## Missing evidence", ""])
    if report_json.missing_evidence:
        for gap in report_json.missing_evidence:
            md_lines.append(f"- {gap}")
    else:
        md_lines.append("- None noted.")

    md_lines.extend(
        [
            "",
            "---",
            f"Generated by StackWatch on {format_iso_utc(generated_at)}. {REPORT_DISCLAIMER}",
            "",
        ]
    )

    return report_json, "\n".join(md_lines)


def render_incident_report(
    db: Session,
    *,
    incident: Incident,
    report_format: Literal["md", "json"],
    role: MembershipRole,
) -> tuple[str, str, str]:
    """Render deterministic Markdown or JSON attachment payload for an incident."""
    report_json, md_text = build_incident_report(db, incident=incident, role=role)
    if report_format == "json":
        return (
            report_json.model_dump_json(indent=2),
            "application/json",
            f"incident-{incident.id}-report.json",
        )
    return (
        md_text,
        "text/markdown; charset=utf-8",
        f"incident-{incident.id}-report.md",
    )
