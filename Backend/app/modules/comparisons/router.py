"""Comparison results and monitor baseline API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from redis import Redis
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import (
    DeploymentContext,
    MonitorContext,
    get_redis,
    load_deployment_for_user,
    load_monitor_for_user,
)
from app.core.pagination import SingleResponse
from app.modules.comparisons import service as comparisons_service
from app.modules.comparisons.schemas import DeploymentComparisonRead, MonitorBaselineRead
from app.modules.organizations.enums import MembershipRole

router = APIRouter(tags=["comparisons"])


@router.get(
    "/deployments/{deployment_id}/comparisons",
    response_model=SingleResponse[list[DeploymentComparisonRead]],
)
def get_deployment_comparisons(
    ctx: DeploymentContext = Depends(load_deployment_for_user(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
) -> SingleResponse[list[DeploymentComparisonRead]]:
    """List before/after comparison verdicts across monitors for a deployment."""
    rows = comparisons_service.list_comparisons_for_deployment(db, deployment_id=ctx.deployment.id)
    return SingleResponse(data=rows)


@router.get(
    "/monitors/{monitor_id}/baseline",
    response_model=SingleResponse[MonitorBaselineRead],
)
def get_monitor_baseline(
    ctx: MonitorContext = Depends(load_monitor_for_user(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
) -> SingleResponse[MonitorBaselineRead]:
    """Return 7-day rolling baseline metrics for a monitor."""
    baseline = comparisons_service.get_cached_or_compute_baseline(
        db, monitor_id=ctx.monitor.id, redis_client=redis_client
    )
    return SingleResponse(data=baseline)
