"""Project report generation, listing, inspection, and file download API routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import (
    ProjectContext,
    get_current_user,
    get_request_context,
    load_project_for_user,
)
from app.core.errors import NotFoundError
from app.core.pagination import SingleResponse
from app.core.time import utcnow
from app.modules.audit.schemas import AuditRequestContext
from app.modules.organizations.enums import MembershipRole, has_min_role
from app.modules.reports import service as reports_service
from app.modules.reports.models import Report
from app.modules.reports.schemas import ReportCreateRequest, ReportPreviewRead, ReportRead
from app.modules.users.models import User

router = APIRouter(tags=["reports"])


def _load_report_for_viewer(
    report_id: UUID,
    db: Session,
    user: User,
) -> Report:
    resolved = reports_service.get_report_for_user(db, report_id=report_id, user_id=user.id)
    if resolved is None:
        raise NotFoundError("Report not found.")
    report, membership = resolved
    if not has_min_role(membership.role, MembershipRole.VIEWER):
        raise NotFoundError("Report not found.")
    return report


@router.post(
    "/projects/{project_id}/reports",
    response_model=SingleResponse[ReportRead],
    status_code=status.HTTP_202_ACCEPTED,
)
def create_project_report(
    payload: ReportCreateRequest,
    ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[ReportRead]:
    """Queue asynchronous generation of an uptime, incidents, or deployments report."""
    report = reports_service.request_report(
        db,
        project=ctx.project,
        user=ctx.user,
        data=payload,
        request_ctx=request_ctx,
    )
    return SingleResponse(data=reports_service.to_report_read(report))


@router.get(
    "/projects/{project_id}/reports",
    response_model=SingleResponse[list[ReportRead]],
)
def list_project_reports(
    ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
) -> SingleResponse[list[ReportRead]]:
    """List generated and queued reports for a project."""
    rows = reports_service.list_project_reports(db, project_id=ctx.project.id)
    return SingleResponse(data=[reports_service.to_report_read(row) for row in rows])


@router.get(
    "/reports/{report_id}",
    response_model=SingleResponse[ReportRead],
)
def get_report_detail(
    report_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SingleResponse[ReportRead]:
    """Fetch metadata and generation status for a report."""
    report = _load_report_for_viewer(report_id, db, user)
    return SingleResponse(data=reports_service.to_report_read(report))


@router.get(
    "/reports/{report_id}/preview",
    response_model=SingleResponse[ReportPreviewRead],
)
def get_report_preview(
    report_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SingleResponse[ReportPreviewRead]:
    """Fetch structured report summary and rows for printable views."""
    report = _load_report_for_viewer(report_id, db, user)
    return SingleResponse(data=reports_service.get_report_preview(db, report))


@router.get("/reports/{report_id}/download")
def download_report_file(
    report_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    """Download completed report bytes as CSV or JSON; returns 404 when expired."""
    report = _load_report_for_viewer(report_id, db, user)
    if report.expires_at <= utcnow() or report.content is None:
        raise NotFoundError("Report has expired or is not ready for download.")

    ext = report.format.value
    filename = f"stackwatch-{report.type.value}-{str(report.id)[:8]}.{ext}"
    return Response(
        content=report.content,
        media_type=report.content_type or "application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
