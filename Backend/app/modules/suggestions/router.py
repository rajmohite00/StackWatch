"""Code suggestion generation, listing, inspection, and rejection API routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from redis import Redis
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import (
    IncidentContext,
    get_current_user,
    get_redis,
    get_request_context,
    load_incident_for_user,
)
from app.core.errors import ForbiddenError, NotFoundError
from app.core.pagination import SingleResponse
from app.modules.ai import queries as ai_queries
from app.modules.ai.models import AiAnalysis
from app.modules.audit.schemas import AuditRequestContext
from app.modules.organizations.enums import MembershipRole, has_min_role
from app.modules.suggestions import pr_service as suggestions_pr_service
from app.modules.suggestions import queries as suggestion_queries
from app.modules.suggestions import service as suggestions_service
from app.modules.suggestions.models import CodeSuggestion
from app.modules.suggestions.schemas import (
    CodeSuggestionCreateRequest,
    CodeSuggestionRead,
    CodeSuggestionRejectRequest,
    CodeSuggestionSummaryRead,
    PullRequestCreateRequest,
    PullRequestProposalRead,
)
from app.modules.users.models import User

router = APIRouter(tags=["suggestions"])


def _load_analysis_for_user(
    analysis_id: UUID,
    min_role: MembershipRole,
    db: Session,
    user: User,
) -> AiAnalysis:
    resolved = ai_queries.get_analysis_for_user(db, analysis_id=analysis_id, user_id=user.id)
    if resolved is None:
        raise NotFoundError("Analysis not found.")
    analysis, _org, membership = resolved
    if not has_min_role(membership.role, min_role):
        raise ForbiddenError()
    return analysis


def _load_suggestion_for_user(
    suggestion_id: UUID,
    min_role: MembershipRole,
    db: Session,
    user: User,
) -> CodeSuggestion:
    resolved = suggestion_queries.get_suggestion_for_user(
        db,
        suggestion_id=suggestion_id,
        user_id=user.id,
    )
    if resolved is None:
        raise NotFoundError("Code suggestion not found.")
    suggestion, _org, membership = resolved
    if not has_min_role(membership.role, min_role):
        raise ForbiddenError()
    return suggestion


@router.post(
    "/analyses/{analysis_id}/code-suggestions",
    response_model=SingleResponse[CodeSuggestionRead],
    status_code=status.HTTP_202_ACCEPTED,
)
def trigger_code_suggestion(
    analysis_id: UUID,
    payload: CodeSuggestionCreateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    redis_client: Redis = Depends(get_redis),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[CodeSuggestionRead]:
    """Queue AI code suggestion generation for a code-related hypothesis."""
    analysis = _load_analysis_for_user(analysis_id, MembershipRole.MEMBER, db, user)
    suggestion = suggestions_service.request_code_suggestion(
        db,
        analysis=analysis,
        user=user,
        hypothesis_index=payload.hypothesis_index,
        redis_client=redis_client,
        request_ctx=request_ctx,
    )
    return SingleResponse(data=suggestions_service.to_suggestion_read(db, suggestion))


@router.get(
    "/incidents/{incident_id}/code-suggestions",
    response_model=SingleResponse[list[CodeSuggestionSummaryRead]],
)
def list_incident_code_suggestions(
    ctx: IncidentContext = Depends(load_incident_for_user(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
) -> SingleResponse[list[CodeSuggestionSummaryRead]]:
    """List code suggestions belonging to an incident."""
    rows = suggestion_queries.list_incident_suggestions(db, incident_id=ctx.incident.id)
    return SingleResponse(
        data=[suggestions_service.to_suggestion_summary_read(row) for row in rows]
    )


@router.get(
    "/code-suggestions/{suggestion_id}",
    response_model=SingleResponse[CodeSuggestionRead],
)
def get_code_suggestion_detail(
    suggestion_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SingleResponse[CodeSuggestionRead]:
    """Fetch a code suggestion with structured diff hunks and metadata."""
    suggestion = _load_suggestion_for_user(suggestion_id, MembershipRole.VIEWER, db, user)
    return SingleResponse(data=suggestions_service.to_suggestion_read(db, suggestion))


@router.post(
    "/code-suggestions/{suggestion_id}/reject",
    response_model=SingleResponse[CodeSuggestionRead],
)
def reject_code_suggestion(
    suggestion_id: UUID,
    payload: CodeSuggestionRejectRequest | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[CodeSuggestionRead]:
    """Reject a generated code suggestion with an optional reason."""
    suggestion = _load_suggestion_for_user(suggestion_id, MembershipRole.MEMBER, db, user)
    updated = suggestions_service.reject_code_suggestion(
        db,
        suggestion=suggestion,
        user=user,
        reason=payload.reason if payload else None,
        request_ctx=request_ctx,
    )
    return SingleResponse(data=suggestions_service.to_suggestion_read(db, updated))


@router.post(
    "/code-suggestions/{suggestion_id}/pull-request",
    response_model=SingleResponse[PullRequestProposalRead],
    status_code=status.HTTP_202_ACCEPTED,
)
def approve_and_create_pull_request(
    suggestion_id: UUID,
    payload: PullRequestCreateRequest,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[PullRequestProposalRead]:
    """Approve a ready code suggestion and enqueue draft PR creation (admin+ only)."""
    suggestion = _load_suggestion_for_user(suggestion_id, MembershipRole.ADMIN, db, user)
    proposal, created = suggestions_pr_service.approve_and_request_pr(
        db,
        suggestion=suggestion,
        user=user,
        data=payload,
        request_ctx=request_ctx,
    )
    response.status_code = status.HTTP_202_ACCEPTED if created else status.HTTP_200_OK
    return SingleResponse(data=suggestions_pr_service.to_pr_proposal_read(db, proposal))


@router.get(
    "/code-suggestions/{suggestion_id}/pull-request",
    response_model=SingleResponse[PullRequestProposalRead | None],
)
def get_code_suggestion_pull_request(
    suggestion_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SingleResponse[PullRequestProposalRead | None]:
    """Fetch the pull request proposal and verification state for a code suggestion."""
    suggestion = _load_suggestion_for_user(suggestion_id, MembershipRole.VIEWER, db, user)
    proposal = suggestion_queries.get_pr_proposal_by_suggestion_id(db, suggestion_id=suggestion.id)
    return SingleResponse(
        data=(
            suggestions_pr_service.to_pr_proposal_read(db, proposal)
            if proposal is not None
            else None
        )
    )
