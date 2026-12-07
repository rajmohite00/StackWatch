"""Check history, metrics, test-check, and live dashboard summary API routes."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import (
    MonitorContext,
    OrgContext,
    ProjectContext,
    load_monitor_for_user,
    load_project_for_user,
    require_org_role,
)
from app.core.pagination import Page, SingleResponse, decode_cursor, encode_cursor
from app.core.ratelimit import rate_limit_dependency
from app.core.time import format_iso_utc, parse_dt
from app.modules.checks import queries as check_queries
from app.modules.checks import service as checks_service
from app.modules.checks.schemas import (
    CheckResultRead,
    CheckTimingsRead,
    MonitorMetricsRead,
    MonitorRegionSummaryRead,
    SslCheckRead,
)
from app.modules.monitors.schemas import MonitorCreate
from app.modules.organizations.enums import MembershipRole, has_min_role
from app.modules.projects.schemas import (
    OrganizationOverviewRead,
    ProjectSummaryRead,
    PublicProjectStatusRead,
)

router = APIRouter(tags=["checks"])


@router.get(
    "/organizations/{org_id}/overview",
    tags=["organizations"],
    response_model=SingleResponse[OrganizationOverviewRead],
)
def get_organization_overview(
    ctx: OrgContext = Depends(require_org_role(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
) -> SingleResponse[OrganizationOverviewRead]:
    """Return live organization KPIs and project status summaries."""
    return SingleResponse(data=checks_service.get_organization_overview_live(db, ctx.organization))


@router.get(
    "/projects/{project_id}/summary",
    tags=["projects"],
    response_model=SingleResponse[ProjectSummaryRead],
)
def get_project_summary(
    tz: str = Query(default="UTC", max_length=64),
    ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
) -> SingleResponse[ProjectSummaryRead]:
    """Return live project uptime, 90-day bar, and monitor summaries."""
    return SingleResponse(data=checks_service.get_project_summary_live(db, ctx.project, tz=tz))


@router.get(
    "/public/status/{slug}",
    tags=["public"],
    response_model=SingleResponse[PublicProjectStatusRead],
    dependencies=[
        Depends(rate_limit_dependency(scope="public_status", limit=120, window_seconds=60))
    ],
)
def get_public_status_page(
    slug: str,
    tz: str = Query(default="UTC", max_length=64),
    db: Session = Depends(get_db),
) -> SingleResponse[PublicProjectStatusRead]:
    """Return sanitized read-only public status data for an enabled project slug."""
    return SingleResponse(data=checks_service.get_public_project_status_live(db, slug=slug, tz=tz))


@router.post(
    "/projects/{project_id}/monitors/test",
    tags=["monitors"],
    response_model=SingleResponse[CheckResultRead],
    dependencies=[
        Depends(rate_limit_dependency(scope="monitor_test", limit=10, window_seconds=60))
    ],
)
def test_monitor_configuration(
    payload: MonitorCreate,
    _ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.MEMBER)),
) -> SingleResponse[CheckResultRead]:
    """Run a synchronous SSRF-guarded test check without storing it."""
    return SingleResponse(data=checks_service.test_configuration(payload))


@router.get("/monitors/{monitor_id}/checks", response_model=Page[CheckResultRead])
def list_monitor_checks(
    from_dt: datetime | None = Query(default=None, alias="from"),
    to_dt: datetime | None = Query(default=None, alias="to"),
    success: bool | None = Query(default=None),
    region: str | None = Query(default=None, max_length=32),
    limit: int = Query(default=25, ge=1, le=100),
    cursor: str | None = Query(default=None),
    ctx: MonitorContext = Depends(load_monitor_for_user(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
) -> Page[CheckResultRead]:
    """List check results for a monitor (response_snippet restricted to member+)."""
    before_checked_at = parse_dt(str(decode_cursor(cursor)["checked_at"])) if cursor else None
    rows = check_queries.list_checks_for_monitor(
        db,
        monitor_id=ctx.monitor.id,
        from_dt=from_dt,
        to_dt=to_dt,
        success=success,
        region=region,
        limit=limit,
        before_checked_at=before_checked_at,
    )
    has_more = len(rows) > limit
    items = rows[:limit]
    include_snippet = has_min_role(ctx.membership.role, MembershipRole.MEMBER)

    next_cursor = (
        encode_cursor({"checked_at": format_iso_utc(items[-1].checked_at)})
        if has_more and items
        else None
    )

    return Page(
        data=[
            CheckResultRead(
                id=r.id,
                checked_at=r.checked_at,
                region=r.region,
                attempt=r.attempt,
                in_maintenance=r.in_maintenance,
                success=r.success,
                status_code=r.status_code,
                response_time_ms=r.response_time_ms,
                timings=CheckTimingsRead(
                    dns_ms=r.dns_ms,
                    connect_ms=r.connect_ms,
                    tls_ms=r.tls_ms,
                    ttfb_ms=r.ttfb_ms,
                ),
                response_size_bytes=r.response_size_bytes,
                error_kind=r.error_kind,
                error_message=r.error_message,
                assertion_failures=r.assertion_failures,
                response_snippet=r.response_snippet if include_snippet else None,
            )
            for r in items
        ],
        next_cursor=next_cursor,
    )


@router.get("/monitors/{monitor_id}/metrics", response_model=SingleResponse[MonitorMetricsRead])
def get_monitor_metrics(
    range: Literal["24h", "7d", "30d", "90d"] = Query(default="24h"),
    tz: str = Query(default="UTC", max_length=64),
    region: str | None = Query(default=None, max_length=32),
    ctx: MonitorContext = Depends(load_monitor_for_user(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
) -> SingleResponse[MonitorMetricsRead]:
    """Return response time buckets and uptime percentage for a monitor."""
    _ = tz
    return SingleResponse(
        data=checks_service.get_metrics(db, ctx.monitor, range_key=range, region=region)
    )


@router.get(
    "/monitors/{monitor_id}/regions",
    response_model=SingleResponse[list[MonitorRegionSummaryRead]],
)
def get_monitor_regions(
    ctx: MonitorContext = Depends(load_monitor_for_user(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
) -> SingleResponse[list[MonitorRegionSummaryRead]]:
    """Return per-region probe status and 24-hour uptime/latency summaries."""
    return SingleResponse(data=checks_service.get_monitor_regions(db, ctx.monitor))


@router.get("/monitors/{monitor_id}/ssl", response_model=SingleResponse[SslCheckRead | None])
def get_monitor_ssl(
    ctx: MonitorContext = Depends(load_monitor_for_user(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
) -> SingleResponse[SslCheckRead | None]:
    """Return latest TLS certificate inspection result for an HTTPS monitor."""
    return SingleResponse(data=checks_service.get_latest_ssl(db, ctx.monitor))
