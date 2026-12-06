"""Incident lifecycle, deduplication, timeline events, and notification fanout."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import after_commit
from app.core.errors import ConflictError
from app.core.time import format_iso_utc, utcnow
from app.modules.incidents import queries as incident_queries
from app.modules.incidents.enums import (
    IncidentResolution,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
)
from app.modules.incidents.models import Incident, IncidentEvent
from app.modules.incidents.schemas import (
    DeploymentRefRead,
    IncidentEventRead,
    IncidentRead,
    LatestAnalysisRefRead,
)
from app.modules.organizations.models import Organization
from app.modules.projects.models import Project
from app.modules.users.models import User
from app.workers.celery_app import celery_app

FAILURE_EVENT_THROTTLE_SECONDS = 5 * 60


def should_append_failure_event(
    *,
    last_event_at: datetime | None,
    now: datetime,
) -> bool:
    """Return True if at least 5 minutes have elapsed since the last failure timeline event."""
    if last_event_at is None:
        return True
    return (now - last_event_at).total_seconds() >= FAILURE_EVENT_THROTTLE_SECONDS


def validate_incident_transition(
    current_status: IncidentStatus,
    target_status: IncidentStatus,
) -> None:
    """Validate manual incident status transitions or raise ConflictError (409)."""
    allowed: dict[IncidentStatus, frozenset[IncidentStatus]] = {
        IncidentStatus.OPEN: frozenset({IncidentStatus.ACKNOWLEDGED, IncidentStatus.RESOLVED}),
        IncidentStatus.ACKNOWLEDGED: frozenset({IncidentStatus.RESOLVED}),
        IncidentStatus.RESOLVED: frozenset(),
    }
    if target_status not in allowed[current_status]:
        raise ConflictError(
            code="invalid_incident_transition",
            message=(
                f"Cannot transition incident from '{current_status.value}' "
                f"to '{target_status.value}'."
            ),
        )


def _lookup_names_for_incidents(
    db: Session,
    incidents: list[Incident],
) -> tuple[
    dict[UUID, str],
    dict[UUID, str],
    dict[UUID, str],
    dict[UUID, DeploymentRefRead],
    dict[UUID, LatestAnalysisRefRead],
]:
    from sqlalchemy import column, table

    incident_ids = [inc.id for inc in incidents]
    project_ids = {inc.project_id for inc in incidents if inc.project_id}
    monitor_ids = {inc.monitor_id for inc in incidents if inc.monitor_id}
    deployment_ids = {inc.deployment_id for inc in incidents if inc.deployment_id}
    user_ids: set[UUID] = set()
    for inc in incidents:
        if inc.acknowledged_by_user_id:
            user_ids.add(inc.acknowledged_by_user_id)
        if inc.resolved_by_user_id:
            user_ids.add(inc.resolved_by_user_id)

    project_names: dict[UUID, str] = {}
    if project_ids:
        for pid, pname in db.execute(
            select(Project.id, Project.name).where(Project.id.in_(project_ids))
        ).all():
            project_names[pid] = pname

    monitor_names: dict[UUID, str] = {}
    if monitor_ids:
        monitors_tbl = table("monitors", column("id"), column("name"))
        for mid, mname in db.execute(
            select(monitors_tbl.c.id, monitors_tbl.c.name).where(monitors_tbl.c.id.in_(monitor_ids))
        ).all():
            if isinstance(mid, UUID) and isinstance(mname, str):
                monitor_names[mid] = mname

    deployments_map: dict[UUID, DeploymentRefRead] = {}
    if deployment_ids:
        dep_tbl = table(
            "deployments",
            column("id"),
            column("external_id"),
            column("environment"),
            column("commit_sha"),
            column("commit_message"),
            column("commit_author"),
            column("finished_at"),
        )
        for row in db.execute(select(dep_tbl).where(dep_tbl.c.id.in_(deployment_ids))).mappings():
            did = row["id"]
            if isinstance(did, UUID):
                deployments_map[did] = DeploymentRefRead(
                    id=did,
                    external_id=str(row["external_id"]),
                    environment=str(row["environment"]),
                    commit_sha=row["commit_sha"],
                    commit_message=row["commit_message"],
                    commit_author=row["commit_author"],
                    finished_at=row["finished_at"],
                )

    user_names: dict[UUID, str] = {}
    if user_ids:
        for uid, uname in db.execute(
            select(User.id, User.full_name).where(User.id.in_(user_ids))
        ).all():
            user_names[uid] = uname

    latest_analyses_map: dict[UUID, LatestAnalysisRefRead] = {}
    if incident_ids:
        ai_tbl = table(
            "ai_analyses",
            column("id"),
            column("incident_id"),
            column("status"),
            column("created_at"),
        )
        rows = db.execute(
            select(ai_tbl.c.incident_id, ai_tbl.c.id, ai_tbl.c.status)
            .where(ai_tbl.c.incident_id.in_(incident_ids))
            .order_by(ai_tbl.c.created_at.desc(), ai_tbl.c.id.desc())
        ).all()
        for inc_id, aid, astatus in rows:
            if (
                isinstance(inc_id, UUID)
                and isinstance(aid, UUID)
                and inc_id not in latest_analyses_map
            ):
                latest_analyses_map[inc_id] = LatestAnalysisRefRead(
                    id=aid,
                    status=str(astatus),
                )

    return project_names, monitor_names, user_names, deployments_map, latest_analyses_map


def serialize_incidents(
    db: Session,
    incidents: list[Incident],
    *,
    monitor_names: dict[UUID, str] | None = None,
) -> list[IncidentRead]:
    """Convert Incident ORM rows into IncidentRead schemas with resolved display names."""
    if not incidents:
        return []
    (
        project_names,
        looked_up_monitors,
        user_names,
        deployments_map,
        latest_analyses_map,
    ) = _lookup_names_for_incidents(db, incidents)
    m_names = {**looked_up_monitors, **(monitor_names or {})}
    return [
        IncidentRead(
            id=inc.id,
            organization_id=inc.organization_id,
            project_id=inc.project_id,
            project_name=project_names.get(inc.project_id),
            monitor_id=inc.monitor_id,
            monitor_name=m_names.get(inc.monitor_id) if inc.monitor_id else None,
            deployment_id=inc.deployment_id,
            deployment=deployments_map.get(inc.deployment_id) if inc.deployment_id else None,
            type=inc.type,
            severity=inc.severity,
            status=inc.status,
            title=inc.title,
            summary=inc.summary,
            dedup_key=inc.dedup_key,
            opened_at=inc.opened_at,
            acknowledged_at=inc.acknowledged_at,
            acknowledged_by_user_id=inc.acknowledged_by_user_id,
            acknowledged_by_name=(
                user_names.get(inc.acknowledged_by_user_id) if inc.acknowledged_by_user_id else None
            ),
            resolved_at=inc.resolved_at,
            resolved_by_user_id=inc.resolved_by_user_id,
            resolved_by_name=(
                user_names.get(inc.resolved_by_user_id) if inc.resolved_by_user_id else None
            ),
            resolution=inc.resolution,
            latest_analysis=latest_analyses_map.get(inc.id),
            created_at=inc.created_at,
            updated_at=inc.updated_at,
        )
        for inc in incidents
    ]


def serialize_events(db: Session, events: list[IncidentEvent]) -> list[IncidentEventRead]:
    """Convert IncidentEvent ORM rows into IncidentEventRead schemas."""
    user_ids = {ev.actor_user_id for ev in events if ev.actor_user_id}
    user_names: dict[UUID, str] = {}
    if user_ids:
        for uid, uname in db.execute(
            select(User.id, User.full_name).where(User.id.in_(user_ids))
        ).all():
            user_names[uid] = uname

    return [
        IncidentEventRead(
            id=ev.id,
            incident_id=ev.incident_id,
            kind=ev.kind,
            actor_user_id=ev.actor_user_id,
            actor_name=user_names.get(ev.actor_user_id) if ev.actor_user_id else None,
            data=dict(ev.data or {}),
            created_at=ev.created_at,
        )
        for ev in events
    ]


def schedule_incident_notification(
    db: Session,
    *,
    incident: Incident,
    event_type: str,
    dedup_key: str,
    monitor_name: str,
    summary_override: str | None = None,
) -> None:
    """Queue notification fanout after the enclosing transaction commits."""
    org = db.get(Organization, incident.organization_id)
    project = db.get(Project, incident.project_id)
    if org is None or project is None:
        return

    settings = get_settings()
    occurred_dt = (
        incident.resolved_at
        if event_type == "incident.resolved" and incident.resolved_at
        else incident.opened_at
    )
    inc_url = f"{settings.public_app_url.rstrip('/')}/o/{org.slug}/incidents/{incident.id}"
    payload_dict: dict[str, Any] = {
        "event_type": event_type,
        "organization_name": org.name,
        "organization_slug": org.slug,
        "project_name": project.name,
        "monitor_name": monitor_name,
        "incident_id": str(incident.id),
        "title": incident.title,
        "severity": incident.severity.value,
        "status": incident.status.value,
        "summary": (summary_override or incident.summary or incident.title)[:1000],
        "occurred_at": format_iso_utc(occurred_dt),
        "incident_url": inc_url,
    }

    org_id_str = str(incident.organization_id)
    inc_id_str = str(incident.id)
    proj_id_str = str(incident.project_id)

    def _enqueue() -> None:
        celery_app.send_task(
            "notifications.deliver_event",
            args=[org_id_str, event_type, inc_id_str, proj_id_str, dedup_key, payload_dict],
            queue="notifications",
        )

    after_commit(db, _enqueue)


def _after_incident_created(
    db: Session,
    *,
    incident: Incident,
    incident_type: IncidentType,
    severity: IncidentSeverity,
    deployment_id: UUID | None,
    monitor_name: str,
    event_data: dict[str, Any] | None,
    notify_event_type: str | None,
    now: datetime,
) -> None:
    db.add(
        IncidentEvent(
            incident_id=incident.id,
            kind="opened",
            actor_user_id=None,
            data={
                "severity": severity.value,
                "type": incident_type.value,
                **(event_data or {}),
            },
            created_at=now,
        )
    )
    if deployment_id is not None and incident_type != IncidentType.DEPLOYMENT_FAILED:
        db.add(
            IncidentEvent(
                incident_id=incident.id,
                kind="deployment_correlated",
                actor_user_id=None,
                data={"deployment_id": str(deployment_id)},
                created_at=now,
            )
        )
    db.flush()

    ev_name = notify_event_type or (
        "ssl.expiring" if incident_type == IncidentType.SSL_EXPIRING else "incident.opened"
    )
    schedule_incident_notification(
        db,
        incident=incident,
        event_type=ev_name,
        dedup_key=f"{ev_name}:{incident.id}",
        monitor_name=monitor_name,
    )

    settings = get_settings()
    if settings.ai_enabled:
        inc_id_str = str(incident.id)
        delay_s = 60 if incident_type == IncidentType.MONITOR_DOWN else 0

        def _enqueue_ai() -> None:
            celery_app.send_task(
                "ai.auto_trigger_for_incident",
                args=[inc_id_str],
                queue="analysis",
                countdown=delay_s,
            )

        after_commit(db, _enqueue_ai)


def open_or_update(
    db: Session,
    *,
    organization_id: UUID,
    project_id: UUID,
    monitor_id: UUID | None,
    deployment_id: UUID | None = None,
    incident_type: IncidentType,
    severity: IncidentSeverity,
    title: str,
    summary: str | None,
    dedup_key: str,
    monitor_name: str,
    event_data: dict[str, Any] | None = None,
    notify_event_type: str | None = None,
) -> tuple[Incident, bool]:
    """Open a new incident if none is unresolved for dedup_key, else append throttled update.

    Returns (incident, created_now).
    """
    now = utcnow()
    new_id = uuid4()
    stmt = (
        pg_insert(Incident)
        .values(
            id=new_id,
            organization_id=organization_id,
            project_id=project_id,
            monitor_id=monitor_id,
            deployment_id=deployment_id,
            type=incident_type,
            severity=severity,
            status=IncidentStatus.OPEN,
            title=title[:200],
            summary=summary[:2000] if summary else None,
            dedup_key=dedup_key[:200],
            opened_at=now,
        )
        .on_conflict_do_nothing(
            index_elements=["dedup_key"],
            index_where=text("status <> 'resolved'"),
        )
        .returning(Incident.id)
    )
    inserted_id = db.scalar(stmt)

    if inserted_id is not None:
        incident = db.get(Incident, inserted_id)
        if incident is None:  # pragma: no cover - defensive
            raise RuntimeError("Inserted incident missing immediately after insert.")
        _after_incident_created(
            db,
            incident=incident,
            incident_type=incident_type,
            severity=severity,
            deployment_id=deployment_id,
            monitor_name=monitor_name,
            event_data=event_data,
            notify_event_type=notify_event_type,
            now=now,
        )
        return incident, True

    existing = incident_queries.get_unresolved_by_dedup_key(db, dedup_key)
    if existing is None:
        # Rare race where existing resolved concurrently; retry insert once cleanly.
        retry_id = uuid4()
        incident = Incident(
            id=retry_id,
            organization_id=organization_id,
            project_id=project_id,
            monitor_id=monitor_id,
            deployment_id=deployment_id,
            type=incident_type,
            severity=severity,
            status=IncidentStatus.OPEN,
            title=title[:200],
            summary=summary[:2000] if summary else None,
            dedup_key=dedup_key[:200],
            opened_at=now,
        )
        db.add(incident)
        db.flush()
        _after_incident_created(
            db,
            incident=incident,
            incident_type=incident_type,
            severity=severity,
            deployment_id=deployment_id,
            monitor_name=monitor_name,
            event_data=event_data,
            notify_event_type=notify_event_type,
            now=now,
        )
        return incident, True

    if summary:
        existing.summary = summary[:2000]

    last_failure_at = db.scalar(
        select(IncidentEvent.created_at)
        .where(
            IncidentEvent.incident_id == existing.id,
            IncidentEvent.kind.in_(("opened", "failure_continued")),
        )
        .order_by(IncidentEvent.created_at.desc(), IncidentEvent.id.desc())
        .limit(1)
    )
    if should_append_failure_event(last_event_at=last_failure_at, now=now):
        db.add(
            IncidentEvent(
                incident_id=existing.id,
                kind="failure_continued",
                actor_user_id=None,
                data=dict(event_data or {}),
                created_at=now,
            )
        )
    db.flush()
    return existing, False


def resolve_auto(
    db: Session,
    *,
    dedup_key: str,
    monitor_name: str,
    reason: str = "Checks recovered.",
    event_data: dict[str, Any] | None = None,
) -> Incident | None:
    """Auto-resolve an active incident matching dedup_key and notify subscribers."""
    incident = incident_queries.get_unresolved_by_dedup_key(db, dedup_key)
    if incident is None:
        return None

    now = utcnow()
    incident.status = IncidentStatus.RESOLVED
    incident.resolved_at = now
    incident.resolution = IncidentResolution.AUTO
    db.add(
        IncidentEvent(
            incident_id=incident.id,
            kind="resolved",
            actor_user_id=None,
            data={"resolution": "auto", "reason": reason, **(event_data or {})},
            created_at=now,
        )
    )
    db.flush()

    schedule_incident_notification(
        db,
        incident=incident,
        event_type="incident.resolved",
        dedup_key=f"incident.resolved:{incident.id}",
        monitor_name=monitor_name,
        summary_override=reason,
    )
    return incident


def transition_incident(
    db: Session,
    *,
    incident: Incident,
    actor: User,
    target_status: IncidentStatus,
    note: str | None = None,
    monitor_name: str | None = None,
) -> Incident:
    """Acknowledge or manually resolve an incident."""
    validate_incident_transition(incident.status, target_status)
    now = utcnow()

    if target_status == IncidentStatus.ACKNOWLEDGED:
        incident.status = IncidentStatus.ACKNOWLEDGED
        incident.acknowledged_at = now
        incident.acknowledged_by_user_id = actor.id
        db.add(
            IncidentEvent(
                incident_id=incident.id,
                kind="acknowledged",
                actor_user_id=actor.id,
                data={"note": note} if note else {},
                created_at=now,
            )
        )
    elif target_status == IncidentStatus.RESOLVED:
        incident.status = IncidentStatus.RESOLVED
        incident.resolved_at = now
        incident.resolved_by_user_id = actor.id
        incident.resolution = IncidentResolution.MANUAL
        db.add(
            IncidentEvent(
                incident_id=incident.id,
                kind="resolved",
                actor_user_id=actor.id,
                data={"resolution": "manual", **({"note": note} if note else {})},
                created_at=now,
            )
        )
        schedule_incident_notification(
            db,
            incident=incident,
            event_type="incident.resolved",
            dedup_key=f"incident.resolved:{incident.id}",
            monitor_name=monitor_name or "Monitor",
            summary_override=note or f"Manually resolved by {actor.full_name}.",
        )

    db.flush()
    return incident


def add_note(
    db: Session,
    *,
    incident: Incident,
    actor: User,
    note: str,
) -> IncidentEvent:
    """Append a manual note event to an incident timeline."""
    event = IncidentEvent(
        incident_id=incident.id,
        kind="note",
        actor_user_id=actor.id,
        data={"note": note},
        created_at=utcnow(),
    )
    db.add(event)
    db.flush()
    return event
