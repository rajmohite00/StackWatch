"""Report generation, quota enforcement, CSV safety, and retention queries."""

from __future__ import annotations

import csv
import io
import json
from collections import defaultdict
from datetime import timedelta
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import after_commit
from app.core.errors import NotFoundError, RateLimitedError
from app.core.time import format_iso_utc, utcnow
from app.modules.audit import service as audit_service
from app.modules.audit.enums import ActorType
from app.modules.audit.schemas import AuditRequestContext
from app.modules.checks.enums import CheckErrorKind
from app.modules.checks.models import CheckResult, CheckRollupHourly
from app.modules.deployments.models import Deployment
from app.modules.incidents.models import Incident
from app.modules.monitors.models import Monitor
from app.modules.organizations import queries as org_queries
from app.modules.organizations.models import Membership
from app.modules.projects.models import Project
from app.modules.reports.enums import ReportFormat, ReportJobStatus, ReportType
from app.modules.reports.models import Report
from app.modules.reports.pdf import render_pdf_bytes
from app.modules.reports.schemas import ReportCreateRequest, ReportPreviewRead, ReportRead
from app.modules.users.models import User
from app.workers.celery_app import celery_app

logger = structlog.get_logger(__name__)

_REPORT_RETENTION_DAYS = 7
_MAX_REPORT_BYTES = 10 * 1024 * 1024
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_csv_cell(value: Any) -> str:
    """Neutralize CSV formula injection (12-SECURITY §8, 08-API §5.13)."""
    if value is None:
        return ""
    text = str(value)
    if text.startswith(_CSV_FORMULA_PREFIXES):
        return f"'{text}"
    return text


def render_csv_bytes(headers: list[str], rows: list[dict[str, Any]]) -> bytes:
    """Serialize report rows as UTF-8 CSV with safe formula sanitization."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([sanitize_csv_cell(h) for h in headers])
    for row in rows:
        writer.writerow([sanitize_csv_cell(row.get(col)) for col in headers])
    return buf.getvalue().encode("utf-8")


def to_report_read(report: Report) -> ReportRead:
    """Serialize Report ORM row without leaking raw binary bytes."""
    now = utcnow()
    return ReportRead(
        id=report.id,
        organization_id=report.organization_id,
        project_id=report.project_id,
        type=report.type,
        format=report.format,
        range_start=report.range_start,
        range_end=report.range_end,
        status=report.status,
        content_type=report.content_type,
        size_bytes=report.size_bytes,
        requested_by_user_id=report.requested_by_user_id,
        expired=report.expires_at <= now,
        expires_at=report.expires_at,
        created_at=report.created_at,
        completed_at=report.completed_at,
    )


def get_report_for_user(
    db: Session, *, report_id: UUID, user_id: UUID
) -> tuple[Report, Membership] | None:
    """Load a report joined with the requesting user's org membership (multi-tenant isolation)."""
    row = db.execute(
        select(Report, Membership)
        .join(Project, Project.id == Report.project_id)
        .join(Membership, Membership.organization_id == Report.organization_id)
        .where(
            Report.id == report_id,
            Project.deleted_at.is_(None),
            Membership.user_id == user_id,
        )
    ).first()
    if row is None:
        return None
    return row[0], row[1]


def list_project_reports(db: Session, *, project_id: UUID) -> list[Report]:
    """List reports for a project, newest first (excludes expired reports)."""
    return list(
        db.scalars(
            select(Report)
            .where(Report.project_id == project_id)
            .order_by(Report.created_at.desc())
            .limit(100)
        ).all()
    )


def request_report(
    db: Session,
    *,
    project: Project,
    user: User,
    data: ReportCreateRequest,
    request_ctx: AuditRequestContext | None = None,
) -> Report:
    """Enforce daily org quota, insert queued report, record audit log, and enqueue worker."""
    now = utcnow()
    limit = org_queries.get_org_resource_limit(
        db,
        organization_id=project.organization_id,
        limit_key="reports_per_day",
        default_value=get_settings().limit_reports_per_org_per_day,
    )
    since = now - timedelta(hours=24)
    daily_count = int(
        db.scalar(
            select(func.count(Report.id)).where(
                Report.organization_id == project.organization_id,
                Report.created_at >= since,
            )
        )
        or 0
    )
    if daily_count >= limit:
        raise RateLimitedError(
            retry_after=3600,
            code="daily_limit_reached",
            message=f"Daily report generation limit ({limit}/day) reached for this organization.",
        )

    report = Report(
        organization_id=project.organization_id,
        project_id=project.id,
        type=data.type,
        format=data.format,
        range_start=data.range_start,
        range_end=data.range_end,
        status=ReportJobStatus.QUEUED,
        requested_by_user_id=user.id,
        expires_at=now + timedelta(days=_REPORT_RETENTION_DAYS),
        created_at=now,
    )
    db.add(report)
    db.flush()

    audit_service.record(
        db,
        organization_id=project.organization_id,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="report.requested",
        target_type="report",
        target_id=str(report.id),
        metadata={
            "project_id": str(project.id),
            "type": data.type.value,
            "format": data.format.value,
            "range_start": format_iso_utc(data.range_start),
            "range_end": format_iso_utc(data.range_end),
        },
        request_ctx=request_ctx,
    )

    rep_id_str = str(report.id)
    after_commit(
        db,
        lambda: celery_app.send_task(
            "reports.generate",
            args=[rep_id_str],
            queue="default",
        ),
    )
    return report


def _build_uptime_dataset(
    db: Session, report: Report
) -> tuple[list[str], list[dict[str, Any]], dict[str, Any]]:
    headers = [
        "date",
        "monitor_id",
        "monitor_name",
        "total_checks",
        "successful_checks",
        "uptime_pct",
        "avg_ms",
        "p95_ms",
    ]
    monitors = list(
        db.scalars(
            select(Monitor)
            .where(Monitor.project_id == report.project_id, Monitor.deleted_at.is_(None))
            .order_by(Monitor.name.asc())
        ).all()
    )
    if not monitors:
        return headers, [], {"total_monitors": 0, "total_checks": 0, "overall_uptime_pct": None}

    monitor_map = {m.id: m.name for m in monitors}
    buckets: dict[tuple[str, UUID], dict[str, Any]] = defaultdict(
        lambda: {"total": 0, "success": 0, "avg_sum": 0, "avg_cnt": 0, "p95_max": None}
    )

    rollups = list(
        db.scalars(
            select(CheckRollupHourly).where(
                CheckRollupHourly.monitor_id.in_(list(monitor_map.keys())),
                CheckRollupHourly.bucket_start >= report.range_start,
                CheckRollupHourly.bucket_start <= report.range_end,
            )
        ).all()
    )
    for r in rollups:
        day_key = r.bucket_start.date().isoformat()
        entry = buckets[(day_key, r.monitor_id)]
        entry["total"] += r.total_count
        entry["success"] += r.success_count
        if r.avg_ms is not None and r.total_count > 0:
            entry["avg_sum"] += r.avg_ms * r.total_count
            entry["avg_cnt"] += r.total_count
        if r.p95_ms is not None:
            entry["p95_max"] = (
                r.p95_ms if entry["p95_max"] is None else max(entry["p95_max"], r.p95_ms)
            )

    if not buckets:
        # Fall back to raw check results (e.g. recent checks not yet rolled up into hourly table)
        raw_checks = list(
            db.scalars(
                select(CheckResult).where(
                    CheckResult.monitor_id.in_(list(monitor_map.keys())),
                    CheckResult.checked_at >= report.range_start,
                    CheckResult.checked_at <= report.range_end,
                )
            ).all()
        )
        per_day_latencies: dict[tuple[str, UUID], list[int]] = defaultdict(list)
        for chk in raw_checks:
            if chk.in_maintenance or chk.error_kind == CheckErrorKind.INTERNAL_ERROR:
                continue
            day_key = chk.checked_at.date().isoformat()
            entry = buckets[(day_key, chk.monitor_id)]
            entry["total"] += 1
            if chk.success:
                entry["success"] += 1
            if chk.response_time_ms is not None:
                entry["avg_sum"] += chk.response_time_ms
                entry["avg_cnt"] += 1
                per_day_latencies[(day_key, chk.monitor_id)].append(chk.response_time_ms)
        for key, vals in per_day_latencies.items():
            sorted_vals = sorted(vals)
            idx = max(0, min(len(sorted_vals) - 1, int(0.95 * (len(sorted_vals) - 1))))
            buckets[key]["p95_max"] = sorted_vals[idx]

    rows: list[dict[str, Any]] = []
    grand_total = 0
    grand_success = 0
    for (day_key, mon_id), stats in sorted(buckets.items()):
        total = int(stats["total"])
        succ = int(stats["success"])
        grand_total += total
        grand_success += succ
        uptime = round((succ / total) * 100.0, 2) if total > 0 else 100.0
        avg_ms = round(stats["avg_sum"] / stats["avg_cnt"], 1) if stats["avg_cnt"] > 0 else None
        rows.append(
            {
                "date": day_key,
                "monitor_id": str(mon_id),
                "monitor_name": monitor_map.get(mon_id, ""),
                "total_checks": total,
                "successful_checks": succ,
                "uptime_pct": uptime,
                "avg_ms": avg_ms,
                "p95_ms": stats["p95_max"],
            }
        )

    summary = {
        "total_monitors": len(monitors),
        "total_checks": grand_total,
        "overall_uptime_pct": round((grand_success / grand_total) * 100.0, 2)
        if grand_total > 0
        else None,
    }
    return headers, rows, summary


def _build_incidents_dataset(
    db: Session, report: Report
) -> tuple[list[str], list[dict[str, Any]], dict[str, Any]]:
    headers = [
        "id",
        "title",
        "type",
        "severity",
        "status",
        "opened_at",
        "resolved_at",
        "duration_seconds",
    ]
    incidents = list(
        db.scalars(
            select(Incident)
            .where(
                Incident.project_id == report.project_id,
                Incident.opened_at >= report.range_start,
                Incident.opened_at <= report.range_end,
            )
            .order_by(Incident.opened_at.desc())
        ).all()
    )
    rows: list[dict[str, Any]] = []
    resolved_count = 0
    for inc in incidents:
        if inc.resolved_at is not None:
            resolved_count += 1
        duration = (
            int((inc.resolved_at - inc.opened_at).total_seconds())
            if inc.resolved_at is not None
            else None
        )
        rows.append(
            {
                "id": str(inc.id),
                "title": inc.title,
                "type": inc.type.value,
                "severity": inc.severity.value,
                "status": inc.status.value,
                "opened_at": format_iso_utc(inc.opened_at),
                "resolved_at": format_iso_utc(inc.resolved_at) if inc.resolved_at else None,
                "duration_seconds": duration,
            }
        )
    summary = {"total_incidents": len(incidents), "resolved_incidents": resolved_count}
    return headers, rows, summary


def _build_deployments_dataset(
    db: Session, report: Report
) -> tuple[list[str], list[dict[str, Any]], dict[str, Any]]:
    headers = [
        "id",
        "external_id",
        "source",
        "environment",
        "status",
        "commit_sha",
        "ref",
        "started_at",
        "finished_at",
    ]
    deployments = list(
        db.scalars(
            select(Deployment)
            .where(
                Deployment.project_id == report.project_id,
                Deployment.started_at >= report.range_start,
                Deployment.started_at <= report.range_end,
            )
            .order_by(Deployment.started_at.desc())
        ).all()
    )
    rows = [
        {
            "id": str(dep.id),
            "external_id": dep.external_id,
            "source": dep.source.value,
            "environment": dep.environment,
            "status": dep.status.value,
            "commit_sha": dep.commit_sha,
            "ref": dep.ref,
            "started_at": format_iso_utc(dep.started_at),
            "finished_at": format_iso_utc(dep.finished_at) if dep.finished_at else None,
        }
        for dep in deployments
    ]
    success_count = sum(1 for dep in deployments if dep.status.value == "success")
    summary = {"total_deployments": len(deployments), "successful_deployments": success_count}
    return headers, rows, summary


def build_report_dataset(
    db: Session, report: Report
) -> tuple[str, list[str], list[dict[str, Any]], dict[str, Any]]:
    """Collect project name, column headers, rows, and summary metrics for any report."""
    project = db.get(Project, report.project_id)
    project_name = project.name if project is not None else "Unknown Project"
    if report.type == ReportType.UPTIME:
        headers, rows, summary = _build_uptime_dataset(db, report)
    elif report.type == ReportType.INCIDENTS:
        headers, rows, summary = _build_incidents_dataset(db, report)
    else:
        headers, rows, summary = _build_deployments_dataset(db, report)
    return project_name, headers, rows, summary


def generate_report(db: Session, *, report_id: UUID) -> Report:
    """Materialize report payload (CSV or JSON) into the reports row up to 10 MB."""
    report = db.get(Report, report_id)
    if report is None:
        raise ValueError(f"Report {report_id} not found.")
    report.status = ReportJobStatus.RUNNING
    db.flush()

    try:
        project_name, headers, rows, summary = build_report_dataset(db, report)
        now = utcnow()
        if report.format == ReportFormat.CSV:
            content_bytes = render_csv_bytes(headers, rows)
            content_type = "text/csv; charset=utf-8"
        elif report.format == ReportFormat.PDF:
            content_bytes = render_pdf_bytes(
                project_name=project_name,
                report_type=report.type.value,
                range_start=format_iso_utc(report.range_start),
                range_end=format_iso_utc(report.range_end),
                generated_at=format_iso_utc(now),
                headers=headers,
                rows=rows,
                summary=summary,
            )
            content_type = "application/pdf"
        else:
            payload = {
                "report_id": str(report.id),
                "project_id": str(report.project_id),
                "project_name": project_name,
                "type": report.type.value,
                "range_start": format_iso_utc(report.range_start),
                "range_end": format_iso_utc(report.range_end),
                "generated_at": format_iso_utc(now),
                "summary": summary,
                "rows": rows,
            }
            content_bytes = json.dumps(payload, indent=2).encode("utf-8")
            content_type = "application/json"

        if len(content_bytes) > _MAX_REPORT_BYTES:
            report.status = ReportJobStatus.FAILED
            report.completed_at = now
            db.flush()
            logger.warning(
                "reports.size_exceeded", report_id=str(report.id), size=len(content_bytes)
            )
            return report

        report.content = content_bytes
        report.content_type = content_type
        report.size_bytes = len(content_bytes)
        report.status = ReportJobStatus.COMPLETED
        report.completed_at = now
        db.flush()
        return report
    except Exception:
        report.status = ReportJobStatus.FAILED
        report.completed_at = utcnow()
        db.flush()
        raise


def get_report_preview(db: Session, report: Report) -> ReportPreviewRead:
    """Return structured headers/rows/summary for /print/reports/[reportId]."""
    if report.expires_at <= utcnow():
        raise NotFoundError("Report has expired.")
    project_name, headers, rows, summary = build_report_dataset(db, report)
    return ReportPreviewRead(
        report=to_report_read(report),
        project_name=project_name,
        headers=headers,
        rows=rows,
        summary=summary,
    )
