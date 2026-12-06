"""AI analysis, feedback, and deterministic incident report API routes."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import (
    IncidentContext,
    get_current_user,
    get_request_context,
    load_incident_for_user,
)
from app.core.errors import ForbiddenError, NotFoundError
from app.core.pagination import SingleResponse
from app.modules.ai import queries as ai_queries
from app.modules.ai import service as ai_service
from app.modules.ai.enums import AnalysisTrigger
from app.modules.ai.models import AiAnalysis
from app.modules.ai.schemas import (
    AnalysisCreateRequest,
    AnalysisFeedbackCreate,
    AnalysisRead,
)
from app.modules.audit.schemas import AuditRequestContext
from app.modules.organizations.enums import MembershipRole, has_min_role
from app.modules.users.models import User

router = APIRouter(tags=["ai"])


def _load_analysis_context(
    analysis_id: UUID,
    min_role: MembershipRole,
    db: Session,
    user: User,
) -> tuple[AiAnalysis, MembershipRole]:
    resolved = ai_queries.get_analysis_for_user(db, analysis_id=analysis_id, user_id=user.id)
    if resolved is None:
        raise NotFoundError("Analysis not found.")
    analysis, _org, membership = resolved
    if not has_min_role(membership.role, min_role):
        raise ForbiddenError()
    return analysis, membership.role


@router.post(
    "/incidents/{incident_id}/analyses",
    response_model=SingleResponse[AnalysisRead],
    status_code=status.HTTP_202_ACCEPTED,
)
def trigger_incident_analysis(
    payload: AnalysisCreateRequest,
    ctx: IncidentContext = Depends(load_incident_for_user(MembershipRole.MEMBER)),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[AnalysisRead]:
    """Queue a new manual AI analysis for an incident."""
    analysis = ai_service.request_analysis(
        db,
        incident=ctx.incident,
        user=ctx.user,
        use_source_code=payload.use_source_code,
        trigger=AnalysisTrigger.MANUAL,
        request_ctx=request_ctx,
    )
    if analysis is None:
        raise RuntimeError("Manual AI analysis unexpectedly returned None.")
    return SingleResponse(
        data=ai_service.to_analysis_read(analysis, role=ctx.membership.role),
    )


@router.get(
    "/incidents/{incident_id}/analyses",
    response_model=SingleResponse[list[AnalysisRead]],
)
def list_incident_analyses(
    ctx: IncidentContext = Depends(load_incident_for_user(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
) -> SingleResponse[list[AnalysisRead]]:
    """List AI analyses for an incident ordered newest-first."""
    rows = ai_queries.list_incident_analyses(db, incident_id=ctx.incident.id)
    fb_map = ai_queries.get_user_feedback_map(
        db,
        analysis_ids=[r.id for r in rows],
        user_id=ctx.user.id,
    )
    return SingleResponse(
        data=[
            ai_service.to_analysis_read(
                r,
                role=ctx.membership.role,
                feedback=fb_map.get(r.id),
            )
            for r in rows
        ]
    )


@router.get(
    "/analyses/{analysis_id}",
    response_model=SingleResponse[AnalysisRead],
)
def get_analysis_detail(
    analysis_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SingleResponse[AnalysisRead]:
    """Fetch a single AI analysis by ID."""
    analysis, role = _load_analysis_context(analysis_id, MembershipRole.VIEWER, db, user)
    fb_map = ai_queries.get_user_feedback_map(
        db,
        analysis_ids=[analysis.id],
        user_id=user.id,
    )
    return SingleResponse(
        data=ai_service.to_analysis_read(
            analysis,
            role=role,
            feedback=fb_map.get(analysis.id),
        )
    )


@router.post(
    "/analyses/{analysis_id}/feedback",
    status_code=status.HTTP_204_NO_CONTENT,
)
def submit_analysis_feedback(
    analysis_id: UUID,
    payload: AnalysisFeedbackCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    """Create or update current user's helpfulness rating for an AI analysis."""
    analysis, _role = _load_analysis_context(analysis_id, MembershipRole.MEMBER, db, user)
    ai_service.submit_feedback(db, analysis=analysis, user=user, data=payload)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/incidents/{incident_id}/report")
def download_incident_report(
    report_format: Literal["md", "json"] = Query(default="md", alias="format"),
    ctx: IncidentContext = Depends(load_incident_for_user(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
) -> Response:
    """Download deterministic incident report (Markdown or JSON) from DB + latest AI analysis."""
    content, media_type, filename = ai_service.render_incident_report(
        db,
        incident=ctx.incident,
        report_format=report_format,
        role=ctx.membership.role,
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
