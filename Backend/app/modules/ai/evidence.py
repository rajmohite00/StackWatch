"""Evidence collection, ranking, token budgeting, and redaction for AI analysis."""

from __future__ import annotations

import json
import re
from datetime import timedelta
from typing import Any
from uuid import UUID

from redis import Redis
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.redaction import (
    is_forbidden_repo_path,
    redact_mapping,
    redact_text,
    strip_url_secrets,
)
from app.core.time import format_iso_utc, utcnow
from app.modules.ai.schemas import EvidenceBundle, EvidenceItem
from app.modules.checks.enums import CheckErrorKind
from app.modules.checks.models import CheckResult, SslCheck
from app.modules.comparisons import service as comparisons_service
from app.modules.comparisons.models import DeploymentComparison
from app.modules.deployments.models import Deployment
from app.modules.error_events import queries as error_event_queries
from app.modules.error_events.models import ErrorEvent
from app.modules.github import service as github_service
from app.modules.github.client import GitHubClient
from app.modules.github.enums import CodeAccessScope, GithubAppKind
from app.modules.incidents.enums import IncidentType
from app.modules.incidents.models import Incident
from app.modules.monitors.models import Monitor
from app.modules.projects.models import Project

MAX_BUNDLE_TOKENS = 24_000
_MAX_SNIPPET_BYTES = 1024
_MAX_DIFF_PATCH_FILES = 8
_MAX_DIFF_PATCH_BYTES = 4096
_MAX_SOURCE_FILES = 5
_MAX_SOURCE_FILE_BYTES = 102_400
_MAX_TOTAL_SOURCE_BYTES = 307_200
_HUNK_HEADER_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", re.MULTILINE)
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


def _extract_relevance_tokens(
    monitor: Monitor | None,
    checks: list[CheckResult],
    error_events: list[ErrorEvent] | None = None,
) -> set[str]:
    tokens: set[str] = set()
    if monitor is not None:
        cleaned_url = strip_url_secrets(monitor.url).lower()
        tokens.update(tok for tok in re.split(r"[^a-z0-9_]+", cleaned_url) if len(tok) >= 3)
    for chk in checks:
        if not chk.success:
            msg = f"{chk.error_message or ''} {chk.response_snippet or ''}".lower()
            tokens.update(tok for tok in re.split(r"[^a-z0-9_]+", msg) if len(tok) >= 3)
    for ev in error_events or []:
        text_bits = [ev.exception_type, ev.message, ev.request_path or ""]
        for frame in ev.frames or []:
            if isinstance(frame, dict):
                text_bits.append(str(frame.get("filename") or ""))
                text_bits.append(str(frame.get("function") or ""))
        combined = " ".join(text_bits).lower()
        tokens.update(tok for tok in re.split(r"[^a-z0-9_]+", combined) if len(tok) >= 3)
    return tokens


def _score_changed_file(file_entry: dict[str, Any], tokens: set[str]) -> tuple[int, int]:
    filename = str(file_entry.get("filename") or "").lower()
    path_tokens = {tok for tok in re.split(r"[^a-z0-9_]+", filename) if len(tok) >= 3}
    overlap = len(tokens & path_tokens)
    churn = int(file_entry.get("additions") or 0) + int(file_entry.get("deletions") or 0)
    return (overlap, churn)


def _slice_around_patch(content: str, patch: str | None, context_lines: int = 80) -> str:
    lines = content.splitlines()
    if not lines:
        return content
    if not patch:
        return "\n".join(lines[: context_lines * 2])
    hunk_ranges: list[tuple[int, int]] = []
    for match in _HUNK_HEADER_RE.finditer(patch):
        start_line = max(1, int(match.group(1)))
        span = max(1, int(match.group(2) or 1))
        lo = max(0, start_line - 1 - context_lines)
        hi = min(len(lines), start_line - 1 + span + context_lines)
        hunk_ranges.append((lo, hi))
    if not hunk_ranges:
        return "\n".join(lines[: context_lines * 2])

    merged: list[tuple[int, int]] = []
    for lo, hi in sorted(hunk_ranges):
        if merged and lo <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        else:
            merged.append((lo, hi))

    chunks: list[str] = []
    for lo, hi in merged:
        numbered = [f"{idx + 1}: {lines[idx]}" for idx in range(lo, hi)]
        chunks.append("\n".join(numbered))
    return "\n...\n".join(chunks)


def build_evidence_bundle(
    db: Session,
    *,
    incident_id: UUID,
    use_source_code: bool = False,
    redis_client: Redis | None = None,
) -> EvidenceBundle:
    """Collect, redact, and budget evidence items for an incident in priority order."""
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

    # 10b. error_events (ingested stack traces near incident opened_at, fallback to latest 5)
    window_events = error_event_queries.list_error_events_near_window(
        db,
        project_id=incident.project_id,
        start=incident.opened_at - timedelta(hours=2),
        end=incident.opened_at + timedelta(hours=2),
        limit=10,
    )
    if not window_events:
        window_events = error_event_queries.list_error_events_for_project(
            db,
            project_id=incident.project_id,
            limit=5,
        )[:5]
    if window_events:
        raw_candidates.append(
            (
                "error_events",
                f"Recent application error events ({len(window_events)})",
                {
                    "events": [
                        {
                            "id": str(ev.id),
                            "occurred_at": format_iso_utc(ev.occurred_at),
                            "environment": ev.environment,
                            "release_sha": ev.release_sha,
                            "exception_type": redact_text(ev.exception_type),
                            "message": _truncate_utf8(redact_text(ev.message), 500),
                            "request_path": ev.request_path,
                            "fingerprint": ev.fingerprint,
                            "frames": (ev.frames or [])[:15],
                            "stacktrace": (
                                _truncate_utf8(redact_text(ev.stacktrace), 2048)
                                if ev.stacktrace
                                else None
                            ),
                            "tags": _sanitize_data(ev.tags),
                        }
                        for ev in window_events
                    ]
                },
                f"project:{incident.project_id}:error_events",
            )
        )

    # 11-13: Source code evidence (ONLY when use_source_code=True AND active grant exists)
    if use_source_code:
        grant_ctx = github_service.get_active_code_access_context(
            db,
            project_id=incident.project_id,
            min_scope=CodeAccessScope.READ,
        )
        target_dep = suspected_dep
        if target_dep is None and recent_deps:
            target_dep = recent_deps[0]

        if grant_ctx is not None and target_dep is not None and target_dep.commit_sha:
            _grant, repo, inst = grant_ctx
            prev_dep = db.scalar(
                select(Deployment)
                .where(
                    Deployment.project_id == incident.project_id,
                    Deployment.id != target_dep.id,
                    Deployment.commit_sha.is_not(None),
                    Deployment.started_at < target_dep.started_at,
                )
                .order_by(Deployment.started_at.desc())
                .limit(1)
            )
            gh_client = GitHubClient(GithubAppKind.CODE_ACCESS)
            changed_files: list[dict[str, Any]] = []
            if (
                prev_dep is not None
                and prev_dep.commit_sha
                and prev_dep.commit_sha != target_dep.commit_sha
            ):
                compare_data = gh_client.compare_commits(
                    inst.github_installation_id,
                    repo.full_name,
                    prev_dep.commit_sha,
                    target_dep.commit_sha,
                    redis_client=redis_client,
                )
                raw_files = compare_data.get("files") or []
                if isinstance(raw_files, list):
                    changed_files = [f for f in raw_files if isinstance(f, dict)][:300]

            # 11. diff_summary
            if changed_files:
                raw_candidates.append(
                    (
                        "diff_summary",
                        "Changed files between previous and suspected deployment",
                        {
                            "base_sha": prev_dep.commit_sha if prev_dep else None,
                            "head_sha": target_dep.commit_sha,
                            "files": [
                                {
                                    "path": str(f.get("filename") or ""),
                                    "status": str(f.get("status") or "modified"),
                                    "additions": int(f.get("additions") or 0),
                                    "deletions": int(f.get("deletions") or 0),
                                }
                                for f in changed_files
                            ],
                        },
                        f"repo:{repo.id}:compare",
                    )
                )

                # Rank non-forbidden files by URL/error/stack-frame token overlap then churn.
                tokens = _extract_relevance_tokens(monitor, recent_checks, window_events)
                safe_files = [
                    f
                    for f in changed_files
                    if not is_forbidden_repo_path(str(f.get("filename") or ""))
                ]
                ranked_files = sorted(
                    safe_files,
                    key=lambda f: _score_changed_file(f, tokens),
                    reverse=True,
                )

                # 12. diff_patch (up to 8 files, <= 4 KB per patch)
                patch_items: list[dict[str, Any]] = []
                patch_by_path: dict[str, str] = {}
                for f in ranked_files[:_MAX_DIFF_PATCH_FILES]:
                    fpath = str(f.get("filename") or "")
                    raw_patch = str(f.get("patch") or "")
                    if not raw_patch:
                        continue
                    safe_patch = _truncate_utf8(
                        redact_text(raw_patch, redact_high_entropy=True),
                        _MAX_DIFF_PATCH_BYTES,
                    )
                    patch_by_path[fpath] = raw_patch
                    patch_items.append({"path": fpath, "patch": safe_patch})

                if patch_items:
                    raw_candidates.append(
                        (
                            "diff_patch",
                            "Ranked deployment diff patches",
                            {"patches": patch_items},
                            f"repo:{repo.id}:patches",
                        )
                    )

                # 13. source_file (up to 5 files, <= 100 KB each, <= 300 KB total)
                total_source_bytes = 0
                for f in ranked_files[:_MAX_SOURCE_FILES]:
                    fpath = str(f.get("filename") or "")
                    fetched = gh_client.get_file_content(
                        inst.github_installation_id,
                        repo.full_name,
                        fpath,
                        target_dep.commit_sha,
                        redis_client=redis_client,
                        max_bytes=_MAX_SOURCE_FILE_BYTES,
                    )
                    if fetched is None:
                        continue
                    text_body, blob_sha = fetched
                    sliced = _slice_around_patch(text_body, patch_by_path.get(fpath))
                    redacted_excerpt = redact_text(sliced, redact_high_entropy=True)
                    excerpt_bytes = len(redacted_excerpt.encode("utf-8", errors="ignore"))
                    if total_source_bytes + excerpt_bytes > _MAX_TOTAL_SOURCE_BYTES:
                        break
                    total_source_bytes += excerpt_bytes
                    raw_candidates.append(
                        (
                            "source_file",
                            f"Source excerpt: {fpath}",
                            {
                                "path": fpath,
                                "ref": target_dep.commit_sha,
                                "blob_sha": blob_sha,
                                "excerpt": redacted_excerpt,
                            },
                            f"repo:{repo.id}:{fpath}",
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
