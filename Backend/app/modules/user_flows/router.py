"""FastAPI router for User Flow Monitoring."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db, set_rls_context
from app.core.deps import ProjectContext, get_current_user, load_project_for_user
from app.core.errors import ForbiddenError, NotFoundError, UnauthenticatedError
from app.modules.organizations.enums import MembershipRole, has_min_role
from app.modules.organizations.models import Membership
from app.modules.user_flows import discovery as flow_discovery
from app.modules.user_flows import service as flow_service
from app.modules.user_flows.enums import FlowTriggerType
from app.modules.user_flows.models import UserFlow, UserFlowExecution
from app.modules.user_flows.schemas import (
    FlowExecutionRead,
    RunnerStepProgressPayload,
    UserFlowCreate,
    UserFlowDetailRead,
    UserFlowListResponse,
    UserFlowUpdate,
)
from app.modules.users.models import User

router = APIRouter(tags=["user-flows"])


@dataclass(frozen=True, slots=True)
class UserFlowContext:
    """Resolved UserFlow joined with the current user's organization membership."""

    flow: UserFlow
    membership: Membership
    user: User


def _load_flow_for_user(min_role: MembershipRole) -> Callable[..., UserFlowContext]:
    def _dependency(
        flow_id: UUID,
        db: Session = Depends(get_db),
        user: User = Depends(get_current_user),
    ) -> UserFlowContext:
        row = db.execute(
            select(UserFlow, Membership)
            .join(Membership, Membership.organization_id == UserFlow.organization_id)
            .where(
                UserFlow.id == flow_id,
                UserFlow.deleted_at.is_(None),
                Membership.user_id == user.id,
            )
        ).first()
        if row is None:
            raise NotFoundError("User flow not found.")
        flow, membership = row[0], row[1]
        if not has_min_role(membership.role, min_role):
            raise ForbiddenError()
        set_rls_context(db, organization_id=flow.organization_id, user_id=user.id)
        return UserFlowContext(flow=flow, membership=membership, user=user)

    return _dependency


@router.get(
    "/projects/{project_id}/flows",
    response_model=UserFlowListResponse,
)
def list_project_flows(
    ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
) -> UserFlowListResponse:
    return flow_service.list_flows_for_project(db, project_id=ctx.project.id)


@router.post(
    "/projects/{project_id}/flows",
    response_model=UserFlowDetailRead,
    status_code=status.HTTP_201_CREATED,
)
def create_project_flow(
    payload: UserFlowCreate,
    ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.MEMBER)),
    db: Session = Depends(get_db),
) -> UserFlowDetailRead:
    return flow_service.create_flow(
        db,
        organization_id=ctx.project.organization_id,
        project_id=ctx.project.id,
        user_id=ctx.user.id,
        payload=payload,
    )


@router.post(
    "/projects/{project_id}/flows/discover",
    response_model=flow_discovery.FlowDiscoveryResponse,
)
def discover_project_flows(
    payload: flow_discovery.FlowDiscoveryRequest,
    ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.MEMBER)),
) -> flow_discovery.FlowDiscoveryResponse:
    """Read-only SSRF-guarded scan proposing flows for explicit user approval."""
    _ = ctx
    return flow_discovery.discover_flows_for_url(payload.url)


@router.get("/flows/runner-status")
def get_runner_status(
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Safe diagnostic endpoint showing active runner mode (never exposes secrets)."""
    import os

    from app.core.config import get_settings
    from app.modules.user_flows.browser import is_playwright_available

    _ = user
    cfg = get_settings()
    return {
        "effective_runner_mode": flow_service._effective_runner_mode(),
        "configured_runner_mode": cfg.flow_runner_mode,
        "env_flow_runner_mode_present": "FLOW_RUNNER_MODE" in os.environ,
        "browser_enabled": cfg.flow_browser_enabled,
        "github_repo_configured": bool(cfg.flow_github_repo.strip()),
        "github_token_configured": bool(cfg.flow_github_token.get_secret_value().strip()),
        "github_workflow": cfg.flow_github_workflow,
        "playwright_available": is_playwright_available(),
    }


@router.get("/flows/{flow_id}", response_model=UserFlowDetailRead)
def get_flow(
    ctx: UserFlowContext = Depends(_load_flow_for_user(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
) -> UserFlowDetailRead:
    return flow_service.get_flow_detail(db, ctx.flow)


@router.patch("/flows/{flow_id}", response_model=UserFlowDetailRead)
def update_flow(
    payload: UserFlowUpdate,
    ctx: UserFlowContext = Depends(_load_flow_for_user(MembershipRole.MEMBER)),
    db: Session = Depends(get_db),
) -> UserFlowDetailRead:
    return flow_service.update_flow(db, ctx.flow, payload)


@router.delete("/flows/{flow_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_flow(
    ctx: UserFlowContext = Depends(_load_flow_for_user(MembershipRole.MEMBER)),
    db: Session = Depends(get_db),
) -> None:
    flow_service.delete_flow(db, ctx.flow)


@router.post(
    "/flows/{flow_id}/run",
    response_model=FlowExecutionRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def trigger_flow_run(
    ctx: UserFlowContext = Depends(_load_flow_for_user(MembershipRole.MEMBER)),
    db: Session = Depends(get_db),
) -> FlowExecutionRead:
    return flow_service.queue_flow_execution(
        db,
        flow=ctx.flow,
        trigger=FlowTriggerType.MANUAL,
        triggered_by_user_id=ctx.user.id,
        enqueue_background=True,
    )


@router.get("/flows/{flow_id}/executions", response_model=list[FlowExecutionRead])
def list_flow_executions(
    limit: int = Query(default=25, ge=1, le=100),
    ctx: UserFlowContext = Depends(_load_flow_for_user(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
) -> list[FlowExecutionRead]:
    return flow_service.list_executions_for_flow(db, flow=ctx.flow, limit=limit)


@router.get("/flows/executions/{execution_id}", response_model=FlowExecutionRead)
def get_flow_execution(
    execution_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> FlowExecutionRead:
    row = db.execute(
        select(UserFlowExecution, UserFlow.name, Membership)
        .join(UserFlow, UserFlow.id == UserFlowExecution.flow_id)
        .join(Membership, Membership.organization_id == UserFlowExecution.organization_id)
        .where(
            UserFlowExecution.id == execution_id,
            Membership.user_id == user.id,
        )
    ).first()
    if row is None:
        raise NotFoundError("Flow execution not found.")
    execution, flow_name, membership = row[0], row[1], row[2]
    if not has_min_role(membership.role, MembershipRole.VIEWER):
        raise ForbiddenError()
    set_rls_context(db, organization_id=execution.organization_id, user_id=user.id)
    return flow_service.get_execution_detail(db, execution=execution, flow_name=flow_name)


@router.get("/flows/runner/executions/{execution_id}/payload")
def runner_fetch_execution_payload(
    execution_id: UUID,
    x_flow_runner_token: str | None = Header(default=None, alias="X-Flow-Runner-Token"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Authenticated endpoint allowing the public GitHub Actions runner to fetch flow steps."""
    if not flow_service.verify_runner_token(execution_id, x_flow_runner_token):
        raise UnauthenticatedError("Invalid or expired flow runner token.")
    return flow_service.build_runner_payload(db, execution_id)


@router.post(
    "/flows/runner/executions/{execution_id}/progress",
    status_code=status.HTTP_204_NO_CONTENT,
)
def runner_report_progress(
    execution_id: UUID,
    payload: RunnerStepProgressPayload,
    x_flow_runner_token: str | None = Header(default=None, alias="X-Flow-Runner-Token"),
    db: Session = Depends(get_db),
) -> None:
    """Authenticated callback for live step-by-step updates from the public runner."""
    if not flow_service.verify_runner_token(execution_id, x_flow_runner_token):
        raise UnauthenticatedError("Invalid or expired flow runner token.")
    flow_service.apply_runner_progress(db, execution_id=execution_id, payload=payload)
