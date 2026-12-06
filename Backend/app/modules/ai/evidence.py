"""Evidence collection, ranking, token budgeting, and redaction for AI analysis."""

from __future__ import annotations

import json
import re
from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.redaction import redact_mapping, redact_text, strip_url_secrets
from app.core.time import format_iso_utc, utcnow
from app.modules.ai.schemas import EvidenceBundle, EvidenceItem
from app.modules.checks.enums import CheckErrorKind
from app.modules.checks.models import CheckResult, SslCheck
from app.modules.comparisons import service as comparisons_service
from app.modules.comparisons.models import DeploymentComparison
from app.modules.deployments.models import Deployment
from app.modules.incidents.enums import IncidentType
from app.modules.incidents.models import Incident
from app.modules.monitors.models import Monitor
from app.modules.projects.models import Project

MAX_BUNDLE_TOKENS = 24_000
_MAX_SNIPPET_BYTES = 1024
_CLOSE_EVIDENCE_RE = re.compile(r"</evidence", re.IGNORECASE)


def estimate_tokens(text: str) -> int:
    """Estimate token count using the 3.5 chars/token heuristic from 11-AI-ENGINE."""
    if not text:
        return 0
    return max(1, int(len(text) / 3.5))


def escape_untrusted_delimiters(text: str) -> str:
    """Neutralize closing </evidence delimiters inside untrusted evidence payloads."""
    return _CLOSE_EVIDENCE_RE.sub(r"<\\/evidence", text)


def _truncate_utf8(text: str, max_bytes: int = _MAX_SNIPPET_BYTES) -> str:
    encoded = text.encode("utf-8", errors="ignore")
    if len(encoded) <= max_bytes:
        return text
    return encoded[:max_bytes].decode("utf-8", errors="ignore") + "...[truncated]"


def _sanitize_data(value: Any) -> Any:
    if isinstance(value, dict):
        return redact_mapping(value)
    if isinstance(value, list):
        return [_sanitize_data(item) for item in value]
    if isinstance(value, str):
        return redact_text(value)
    return value


def build_evidence_bundle(
    db: Session,
    *,
    incident_id: UUID,
    use_source_code: bool = False,
) -> EvidenceBundle:
    """Collect, redact, and budget evidence items for an incident in priority order."""
    _ = use_source_code  # Source code excerpts arrive in Phase 8 with code_access_grants.

    incident = db.get(Incident, incident_id)
    if incident is None:
        return EvidenceBundle(
            items=[], missing_evidence_hints=["Incident not found."], estimated_tokens=0
        )

    project = db.get(Project, incident.project_id)
    monitor = db.get(Monitor, incident.monitor_id) if incident.monitor_id else None
    now = incident.resolved_at or utcnow()
    duration_seconds = max(0, int((now - incident.opened_at).total_seconds()))

    raw_candidates: list[tuple[str, str, dict[str, Any], str | None]] = []

    # 1. incident (always)
    raw_candidates.append(
        (
            "incident",
            "Incident summary",
            {
                "incident_id": str(incident.id),
                "type": incident.type.value,
                "severity": incident.severity.value,
                "status": incident.status.value,
                "title": redact_text(incident.title),
                "summary": redact_text(incident.summary or ""),
                "opened_at": format_iso_utc(incident.opened_at),
                "duration_seconds": duration_seconds,
                "project_name": project.name if project else None,
                "environment": project.environment if project else None,
                "monitor_name": monitor.name if monitor else None,
                "monitor_url": strip_url_secrets(monitor.url) if monitor else None,
            },
            f"incident:{incident.id}",
        )
    )

    recent_checks: list[CheckResult] = []
    if monitor is not None:
        recent_checks = list(
            db.scalars(
                select(CheckResult)
                .where(CheckResult.monitor_id == monitor.id)
                .order_by(CheckResult.checked_at.desc(), CheckResult.id.desc())
                .limit(30)
            ).all()
        )

        # 2. check_summary (always for monitor incidents)
        raw_candidates.append(
            (
                "check_summary",
                f"Last {len(recent_checks)} monitor check(s)",
                {
                    "monitor_id": str(monitor.id),
                    "checks": [
                        {
                            "checked_at": format_iso_utc(c.checked_at),
                            "success": c.success,
                            "status_code": c.status_code,
                            "response_time_ms": c.response_time_ms,
                            "error_kind": c.error_kind.value if c.error_kind else None,
                        }
                        for c in recent_checks
                    ],
                },
                f"monitor:{monitor.id}",
            )
        )

        # 3. failure_samples (up to 3 distinct failures, redacted snippet <= 1 KB)
        failures = [c for c in recent_checks if not c.success]
        samples: list[dict[str, Any]] = []
        seen_signatures: set[tuple[int | None, str | None, str | None]] = set()
        for chk in failures:
            sig = (
                chk.status_code,
                chk.error_kind.value if chk.error_kind else None,
                (chk.error_message or "")[:80],
            )
            if sig in seen_signatures and len(samples) > 0:
                continue
            seen_signatures.add(sig)
            snippet = _truncate_utf8(redact_text(chk.response_snippet or ""))
            samples.append(
                {
                    "checked_at": format_iso_utc(chk.checked_at),
                    "status_code": chk.status_code,
                    "error_kind": chk.error_kind.value if chk.error_kind else None,
                    "error_message": redact_text(chk.error_message or ""),
                    "response_snippet": snippet or None,
                    "assertion_failures": _sanitize_data(chk.assertion_failures or []),
                }
            )
            if len(samples) >= 3:
                break

        raw_candidates.append(
            (
                "failure_samples",
                "Distinct failure responses",
                {"samples": samples},
                f"monitor:{monitor.id}:failures",
            )
        )

        # 4. timing_breakdown (before vs during incident)
        before_start = incident.opened_at - timedelta(hours=1)
        before_row = db.execute(
            select(
                func.avg(CheckResult.dns_ms),
                func.avg(CheckResult.connect_ms),
                func.avg(CheckResult.tls_ms),
                func.avg(CheckResult.ttfb_ms),
                func.count(CheckResult.id),
            ).where(
                CheckResult.monitor_id == monitor.id,
                CheckResult.checked_at >= before_start,
                CheckResult.checked_at < incident.opened_at,
                CheckResult.error_kind.is_distinct_from(CheckErrorKind.INTERNAL_ERROR),
            )
        ).first()
        during_row = db.execute(
            select(
                func.avg(CheckResult.dns_ms),
                func.avg(CheckResult.connect_ms),
                func.avg(CheckResult.tls_ms),
                func.avg(CheckResult.ttfb_ms),
                func.count(CheckResult.id),
            ).where(
                CheckResult.monitor_id == monitor.id,
                CheckResult.checked_at >= incident.opened_at,
                CheckResult.error_kind.is_distinct_from(CheckErrorKind.INTERNAL_ERROR),
            )
        ).first()

        def _timing_dict(row: Any) -> dict[str, Any]:
            if row is None:
                return {
                    "samples": 0,
                    "dns_ms": None,
                    "connect_ms": None,
                    "tls_ms": None,
                    "ttfb_ms": None,
                }
            return {
                "samples": int(row[4] or 0),
                "dns_ms": round(float(row[0]), 1) if row[0] is not None else None,
                "connect_ms": round(float(row[1]), 1) if row[1] is not None else None,
                "tls_ms": round(float(row[2]), 1) if row[2] is not None else None,
                "ttfb_ms": round(float(row[3]), 1) if row[3] is not None else None,
            }

        raw_candidates.append(
            (
                "timing_breakdown",
                "Average network/HTTP timing breakdown",
                {
                    "before_incident": _timing_dict(before_row),
                    "during_incident": _timing_dict(during_row),
                },
                f"monitor:{monitor.id}:timings",
            )
        )

        # 5. baseline (7-day p50/p95/error rate)
        baseline_stats = comparisons_service.compute_window_stats(
            db,
            monitor_id=monitor.id,
            start=incident.opened_at - timedelta(days=7),
            end=incident.opened_at,
        )
        raw_candidates.append(
            (
                "baseline",
                "7-day monitor performance baseline",
                {
                    "samples": baseline_stats.samples,
                    "uptime_pct": baseline_stats.uptime_pct,
                    "error_rate": baseline_stats.error_rate,
                    "p50_ms": baseline_stats.p50_ms,
                    "p95_ms": baseline_stats.p95_ms,
                },
                f"monitor:{monitor.id}:baseline",
            )
        )

    # 6. deployment (suspected deployment)
    suspected_dep = db.get(Deployment, incident.deployment_id) if incident.deployment_id else None
    if suspected_dep is not None:
        dep_ref_time = suspected_dep.finished_at or suspected_dep.started_at
        delta_minutes = round((incident.opened_at - dep_ref_time).total_seconds() / 60.0, 1)
        raw_candidates.append(
            (
                "deployment",
                "Suspected correlated deployment",
                {
                    "deployment_id": str(suspected_dep.id),
                    "external_id": suspected_dep.external_id,
                    "environment": suspected_dep.environment,
                    "status": suspected_dep.status.value,
                    "source": suspected_dep.source.value,
                    "commit_sha": suspected_dep.commit_sha,
                    "ref": suspected_dep.ref,
                    "commit_message": redact_text(suspected_dep.commit_message or ""),
                    "commit_author": redact_text(suspected_dep.commit_author or ""),
                    "minutes_before_incident": delta_minutes,
                    "finished_at": format_iso_utc(suspected_dep.finished_at)
                    if suspected_dep.finished_at
                    else None,
                },
                f"deployment:{suspected_dep.id}",
            )
        )

        # 7. comparison (before/after stats and fired rules)
        if monitor is not None:
            comp_rows = list(
                db.scalars(
                    select(DeploymentComparison)
                    .where(
                        DeploymentComparison.deployment_id == suspected_dep.id,
                        DeploymentComparison.monitor_id == monitor.id,
                    )
                    .order_by(DeploymentComparison.evaluated_at.desc())
                    .limit(2)
                ).all()
            )
            if comp_rows:
                chosen_comp = next(
                    (c for c in comp_rows if c.phase.value == "final"),
                    comp_rows[0],
                )
                raw_candidates.append(
                    (
                        "comparison",
                        "Deployment before/after comparison",
                        {
                            "phase": chosen_comp.phase.value,
                            "verdict": chosen_comp.verdict.value,
                            "before_stats": _sanitize_data(chosen_comp.before_stats),
                            "after_stats": _sanitize_data(chosen_comp.after_stats),
                            "reasons": _sanitize_data(chosen_comp.reasons),
                        },
                        f"comparison:{chosen_comp.id}",
                    )
                )

    # 8. recent_deployments (up to 5 previous deployments in project)
    recent_dep_query = select(Deployment).where(Deployment.project_id == incident.project_id)
    if suspected_dep is not None:
        recent_dep_query = recent_dep_query.where(Deployment.id != suspected_dep.id)
    recent_deps = list(
        db.scalars(recent_dep_query.order_by(Deployment.started_at.desc()).limit(5)).all()
    )
    if recent_deps:
        raw_candidates.append(
            (
                "recent_deployments",
                "Recent prior deployments",
                {
                    "deployments": [
                        {
                            "deployment_id": str(d.id),
                            "environment": d.environment,
                            "status": d.status.value,
                            "commit_sha": d.commit_sha,
                            "commit_message": redact_text(d.commit_message or "")[:200],
                            "started_at": format_iso_utc(d.started_at),
                        }
                        for d in recent_deps
                    ]
                },
                f"project:{incident.project_id}:deployments",
            )
        )

    # 9. ssl (SSL incidents)
    if (
        incident.type in (IncidentType.SSL_EXPIRING, IncidentType.SSL_INVALID)
        and monitor is not None
    ):
        latest_ssl = db.scalar(
            select(SslCheck)
            .where(SslCheck.monitor_id == monitor.id)
            .order_by(SslCheck.checked_at.desc())
            .limit(1)
        )
        if latest_ssl is not None:
            raw_candidates.append(
                (
                    "ssl",
                    "Latest SSL certificate inspection",
                    {
                        "hostname": latest_ssl.hostname,
                        "is_valid": latest_ssl.is_valid,
                        "validation_error": redact_text(latest_ssl.validation_error or "") or None,
                        "issuer": redact_text(latest_ssl.issuer or "") or None,
                        "subject": redact_text(latest_ssl.subject or "") or None,
                        "not_after": format_iso_utc(latest_ssl.not_after)
                        if latest_ssl.not_after
                        else None,
                        "days_remaining": latest_ssl.days_remaining,
                    },
                    f"ssl_check:{latest_ssl.id}",
                )
            )

    # 10. other_monitors (project sibling monitors)
    sibling_query = select(Monitor).where(
        Monitor.project_id == incident.project_id,
        Monitor.deleted_at.is_(None),
    )
    if monitor is not None:
        sibling_query = sibling_query.where(Monitor.id != monitor.id)
    siblings = list(db.scalars(sibling_query.order_by(Monitor.name.asc()).limit(15)).all())
    raw_candidates.append(
        (
            "other_monitors",
            "Sibling monitor states in project",
            {
                "monitors": [
                    {
                        "id": str(m.id),
                        "name": m.name,
                        "state": m.current_state.value,
                        "status": m.status.value,
                    }
                    for m in siblings
                ]
            },
            f"project:{incident.project_id}:monitors",
        )
    )

    items: list[EvidenceItem] = []
    missing_hints: list[str] = []
    running_tokens = 0

    for idx, (kind, title, data, source_ref) in enumerate(raw_candidates, start=1):
        sanitized_data = _sanitize_data(data)
        candidate = EvidenceItem(
            id=f"ev_{idx}",
            kind=kind,
            title=redact_text(title),
            data=sanitized_data,
            source_ref=source_ref,
        )
        serialized = json.dumps(candidate.model_dump(mode="json"), separators=(",", ":"))
        item_tokens = estimate_tokens(serialized)
        if items and (running_tokens + item_tokens > MAX_BUNDLE_TOKENS):
            missing_hints.append(f"{kind} omitted due to 24,000 token evidence budget.")
            continue
        items.append(candidate)
        running_tokens += item_tokens

    return EvidenceBundle(
        items=items,
        missing_evidence_hints=missing_hints,
        estimated_tokens=running_tokens,
    )
