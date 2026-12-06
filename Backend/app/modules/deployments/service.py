"""Deployment ingestion, deploy-token authentication, GitHub webhook sync, and incidents."""

from __future__ import annotations

import contextlib
import json
from datetime import datetime
from uuid import UUID

from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import column, select, table
from sqlalchemy.orm import Session

from app.core.db import after_commit
from app.core.errors import UnauthenticatedError
from app.core.security import constant_time_compare, hash_token
from app.core.time import utcnow
from app.modules.deployments.enums import DeploymentSource, DeploymentStatus
from app.modules.deployments.models import Deployment
from app.modules.deployments.schemas import DeploymentIngestRequest, DeploymentRead
from app.modules.github import queries as github_queries
from app.modules.github.enums import WebhookDeliveryStatus
from app.modules.github.models import Repository
from app.modules.github.webhooks import MappedDeploymentEvent, map_deployment_webhook
from app.modules.incidents import service as incidents_service
from app.modules.incidents.enums import IncidentSeverity, IncidentType
from app.modules.organizations.models import Organization
from app.modules.projects.enums import DeploymentSourceMode
from app.modules.projects.models import Project, ProjectDeployToken
from app.workers.celery_app import celery_app

_TERMINAL_STATUSES = frozenset(
    {
        DeploymentStatus.SUCCESS,
        DeploymentStatus.FAILURE,
        DeploymentStatus.ERROR,
        DeploymentStatus.INACTIVE,
    }
)
_IDEMPOTENCY_TTL_SECONDS = 24 * 3600


def parse_deploy_token_prefix(raw_token: str) -> str | None:
    """Extract the 8-character prefix from a swd_<prefix>_<secret> deploy token."""
    cleaned = raw_token.strip()
    if not cleaned.startswith("swd_"):
        return None
    parts = cleaned.split("_", 2)
    if len(parts) != 3 or len(parts[1]) != 8 or not parts[2]:
        return None
    return parts[1]


def authenticate_deploy_token(db: Session, raw_token: str) -> tuple[ProjectDeployToken, Project]:
    """Authenticate Bearer deploy token in constant time and verify active project/org."""
    prefix = parse_deploy_token_prefix(raw_token)
    if prefix is None:
        raise UnauthenticatedError(
            code="invalid_deploy_token",
            message="Invalid or revoked deploy token.",
        )

    token_row = db.scalar(
        select(ProjectDeployToken).where(ProjectDeployToken.token_prefix == prefix)
    )
    if (
        token_row is None
        or token_row.revoked_at is not None
        or not constant_time_compare(hash_token(raw_token.strip()), token_row.token_hash)
    ):
        raise UnauthenticatedError(
            code="invalid_deploy_token",
            message="Invalid or revoked deploy token.",
        )

    project = db.get(Project, token_row.project_id)
    org = db.get(Organization, token_row.organization_id)
    if (
        project is None
        or project.deleted_at is not None
        or org is None
        or org.deleted_at is not None
    ):
        raise UnauthenticatedError(
            code="invalid_deploy_token",
            message="Deploy token project is no longer active.",
        )

    token_row.last_used_at = utcnow()
    db.flush()
    return token_row, project


_FINAL_VERDICT_PRIORITY: dict[str, int] = {
    "regressed": 4,
    "unchanged": 3,
    "improved": 2,
    "insufficient_data": 1,
}


def resolve_deployment_verdicts(db: Session, deployments: list[Deployment]) -> dict[UUID, str]:
    """Compute worst final comparison verdict per deployment, or 'pending' before final run."""
    if not deployments:
        return {}
    dep_ids = [d.id for d in deployments]
    comp_tbl = table(
        "deployment_comparisons",
        column("deployment_id"),
        column("phase"),
        column("verdict"),
    )
    rows = db.execute(
        select(comp_tbl.c.deployment_id, comp_tbl.c.verdict).where(
            comp_tbl.c.deployment_id.in_(dep_ids),
            comp_tbl.c.phase == "final",
        )
    ).all()

    worst_by_dep: dict[UUID, str] = {}
    for did, verdict in rows:
        if not isinstance(did, UUID) or not verdict:
            continue
        v_str = str(verdict)
        prev = worst_by_dep.get(did)
        if prev is None or _FINAL_VERDICT_PRIORITY.get(v_str, 0) > _FINAL_VERDICT_PRIORITY.get(
            prev, 0
        ):
            worst_by_dep[did] = v_str
    return worst_by_dep


def to_deployment_read(
    deployment: Deployment,
    *,
    project_name: str | None = None,
    verdict_override: str | None = None,
) -> DeploymentRead:
    """Serialize a Deployment ORM model to DeploymentRead."""
    resolved_verdict = (
        verdict_override
        if verdict_override is not None
        else ("pending" if deployment.status == DeploymentStatus.SUCCESS else None)
    )
    return DeploymentRead(
        id=deployment.id,
        organization_id=deployment.organization_id,
        project_id=deployment.project_id,
        project_name=project_name,
        repository_id=deployment.repository_id,
        source=deployment.source,
        external_id=deployment.external_id,
        environment=deployment.environment,
        status=deployment.status,
        commit_sha=deployment.commit_sha,
        commit_message=deployment.commit_message,
        commit_author=deployment.commit_author,
        ref=deployment.ref,
        html_url=deployment.html_url,
        started_at=deployment.started_at,
        finished_at=deployment.finished_at,
        verdict=resolved_verdict,
        inferred=deployment.source == DeploymentSource.PUSH,
        created_at=deployment.created_at,
    )


def _sync_deployment_incident(db: Session, *, deployment: Deployment, project: Project) -> None:
    dedup_key = f"deployment_failed:{deployment.id}"
    if deployment.status in (DeploymentStatus.FAILURE, DeploymentStatus.ERROR):
        sha_short = f" ({deployment.commit_sha[:7]})" if deployment.commit_sha else ""
        msg = (
            deployment.commit_message or f"Deployment status reported as {deployment.status.value}."
        )
        incidents_service.open_or_update(
            db,
            organization_id=deployment.organization_id,
            project_id=project.id,
            monitor_id=None,
            deployment_id=deployment.id,
            incident_type=IncidentType.DEPLOYMENT_FAILED,
            severity=IncidentSeverity.MINOR,
            title=f"Deployment failed for {project.name} [{deployment.environment}]{sha_short}",
            summary=msg[:2000],
            dedup_key=dedup_key,
            monitor_name=project.name,
            event_data={
                "deployment_id": str(deployment.id),
                "source": deployment.source.value,
                "environment": deployment.environment,
                "commit_sha": deployment.commit_sha,
                "status": deployment.status.value,
            },
            notify_event_type="deployment.failed",
        )
    elif deployment.status == DeploymentStatus.SUCCESS:
        incidents_service.resolve_auto(
            db,
            dedup_key=dedup_key,
            monitor_name=project.name,
            reason=f"Deployment {deployment.external_id} succeeded.",
            event_data={"deployment_id": str(deployment.id)},
        )
        dep_id_str = str(deployment.id)
        after_commit(
            db,
            lambda: celery_app.send_task(
                "suggestions.verify_fix_for_deployment",
                args=[dep_id_str],
                queue="analysis",
            ),
        )


def upsert_deployment(
    db: Session,
    *,
    project: Project,
    repository_id: UUID | None,
    source: DeploymentSource,
    external_id: str,
    environment: str,
    status: DeploymentStatus,
    commit_sha: str | None,
    commit_message: str | None,
    commit_author: str | None,
    ref: str | None,
    html_url: str | None,
    started_at: datetime,
    finished_at: datetime | None,
) -> tuple[Deployment, bool]:
    """Insert or update a deployment uniquely identified by (project_id, source, external_id)."""
    existing = db.scalar(
        select(Deployment).where(
            Deployment.project_id == project.id,
            Deployment.source == source,
            Deployment.external_id == external_id,
        )
    )
    now = utcnow()
    effective_finished = finished_at
    if status in _TERMINAL_STATUSES and effective_finished is None:
        effective_finished = now

    if existing is None:
        dep = Deployment(
            organization_id=project.organization_id,
            project_id=project.id,
            repository_id=repository_id,
            source=source,
            external_id=external_id[:100],
            environment=environment[:40],
            status=status,
            commit_sha=commit_sha[:40] if commit_sha else None,
            commit_message=commit_message[:1000] if commit_message else None,
            commit_author=commit_author[:200] if commit_author else None,
            ref=ref[:255] if ref else None,
            html_url=html_url[:500] if html_url else None,
            started_at=started_at,
            finished_at=effective_finished,
        )
        db.add(dep)
        db.flush()
        _sync_deployment_incident(db, deployment=dep, project=project)
        return dep, True

    existing.environment = environment[:40]
    existing.status = status
    if repository_id is not None:
        existing.repository_id = repository_id
    if commit_sha is not None:
        existing.commit_sha = commit_sha[:40]
    if commit_message is not None:
        existing.commit_message = commit_message[:1000]
    if commit_author is not None:
        existing.commit_author = commit_author[:200]
    if ref is not None:
        existing.ref = ref[:255]
    if html_url is not None:
        existing.html_url = html_url[:500]
    if existing.finished_at is None and effective_finished is not None:
        existing.finished_at = effective_finished

    db.flush()
    _sync_deployment_incident(db, deployment=existing, project=project)
    return existing, False


def ingest_api_deployment(
    db: Session,
    *,
    project: Project,
    payload: DeploymentIngestRequest,
    idempotency_key: str | None = None,
    redis_client: Redis | None = None,
) -> tuple[Deployment, bool]:
    """Ingest a deployment via deploy token, honoring optional Idempotency-Key for 24h."""
    cache_key: str | None = None
    if idempotency_key and redis_client is not None:
        key_digest = hash_token(idempotency_key.strip())
        cache_key = f"deploy:idem:{project.id}:{key_digest}"
        try:
            cached = redis_client.get(cache_key)
            if isinstance(cached, str) and cached:
                parsed = json.loads(cached)
                existing = db.get(Deployment, UUID(str(parsed["deployment_id"])))
                if existing is not None:
                    return existing, False
        except (RedisError, ValueError, KeyError, json.JSONDecodeError):
            pass

    dep, created = upsert_deployment(
        db,
        project=project,
        repository_id=project.repository_id,
        source=DeploymentSource.API,
        external_id=payload.external_id,
        environment=payload.environment,
        status=payload.status,
        commit_sha=payload.commit_sha,
        commit_message=payload.commit_message,
        commit_author=payload.commit_author,
        ref=payload.ref,
        html_url=payload.url,
        started_at=payload.started_at or utcnow(),
        finished_at=payload.finished_at,
    )

    if cache_key is not None and redis_client is not None:
        with contextlib.suppress(RedisError):
            redis_client.set(
                cache_key,
                json.dumps({"deployment_id": str(dep.id)}),
                ex=_IDEMPOTENCY_TTL_SECONDS,
            )

    return dep, created


def project_matches_deployment_event(
    project: Project,
    *,
    repo: Repository,
    mapped: MappedDeploymentEvent,
) -> bool:
    """Return True if a project's deployment source configuration accepts this GitHub event."""
    if mapped.source == "github_deployment":
        return (
            project.deployment_source == DeploymentSourceMode.GITHUB_DEPLOYMENTS
            and project.environment.strip().lower() == mapped.environment.strip().lower()
        )
    if mapped.source == "workflow_run":
        if project.deployment_source != DeploymentSourceMode.WORKFLOW_RUNS:
            return False
        if (project.deployment_workflow_name or "").strip() != (mapped.workflow_name or "").strip():
            return False
        return not (
            project.deployment_branch
            and project.deployment_branch.strip() != (mapped.branch_name or "")
        )
    if mapped.source == "push":
        if project.deployment_source != DeploymentSourceMode.PUSH_TO_BRANCH:
            return False
        expected_branch = (project.deployment_branch or repo.default_branch).strip()
        return expected_branch == (mapped.branch_name or "")
    return False


def process_webhook_deployment_event(db: Session, delivery_id: str) -> str:
    """Handle deployment/workflow_run/push webhook deliveries into Deployments."""
    delivery = github_queries.get_webhook_delivery_by_id(db, delivery_id)
    if delivery is None:
        return "missing"

    now = utcnow()
    payload = delivery.payload if isinstance(delivery.payload, dict) else {}
    mapped = map_deployment_webhook(
        app_kind=delivery.app_kind,
        event=delivery.event,
        action=delivery.action,
        payload=payload,
    )
    if mapped is None or delivery.github_installation_id is None:
        delivery.status = WebhookDeliveryStatus.IGNORED
        delivery.processed_at = now
        return delivery.status.value

    inst = github_queries.get_installation_by_external_id(
        db,
        app_kind=delivery.app_kind,
        github_installation_id=delivery.github_installation_id,
    )
    if inst is None or inst.removed_at is not None:
        delivery.status = WebhookDeliveryStatus.IGNORED
        delivery.processed_at = now
        return delivery.status.value

    repo = db.scalar(
        select(Repository).where(
            Repository.organization_id == inst.organization_id,
            Repository.github_repo_id == mapped.repo_github_id,
            Repository.removed_at.is_(None),
        )
    )
    if repo is None:
        delivery.status = WebhookDeliveryStatus.IGNORED
        delivery.processed_at = now
        return delivery.status.value

    projects = db.scalars(
        select(Project).where(
            Project.repository_id == repo.id,
            Project.deleted_at.is_(None),
        )
    ).all()

    matched = 0
    for project in projects:
        if not project_matches_deployment_event(project, repo=repo, mapped=mapped):
            continue
        matched += 1
        upsert_deployment(
            db,
            project=project,
            repository_id=repo.id,
            source=DeploymentSource(mapped.source),
            external_id=mapped.external_id,
            environment=mapped.environment,
            status=DeploymentStatus(mapped.status),
            commit_sha=mapped.commit_sha,
            commit_message=mapped.commit_message,
            commit_author=mapped.commit_author,
            ref=mapped.ref,
            html_url=mapped.html_url,
            started_at=mapped.started_at,
            finished_at=mapped.finished_at,
        )

    delivery.status = (
        WebhookDeliveryStatus.PROCESSED if matched > 0 else WebhookDeliveryStatus.IGNORED
    )
    delivery.processed_at = now
    return delivery.status.value
