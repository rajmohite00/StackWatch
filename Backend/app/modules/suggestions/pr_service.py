"""Approval-based draft PR creation, GitHub webhook sync, and post-merge fix verification."""

from __future__ import annotations

import contextlib
from datetime import timedelta
from typing import Any
from uuid import UUID

import structlog
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import after_commit
from app.core.errors import (
    ConflictError,
    ExternalServiceError,
    ForbiddenError,
    ValidationFailedError,
)
from app.core.time import format_iso_utc, utcnow
from app.modules.audit import service as audit_service
from app.modules.audit.enums import ActorType
from app.modules.audit.schemas import AuditRequestContext
from app.modules.comparisons import service as comparisons_service
from app.modules.deployments.enums import DeploymentStatus
from app.modules.deployments.models import Deployment
from app.modules.github import queries as github_queries
from app.modules.github import service as github_service
from app.modules.github.client import GitHubClient
from app.modules.github.enums import CodeAccessScope, GithubAppKind, WebhookDeliveryStatus
from app.modules.github.models import Repository
from app.modules.incidents import service as incidents_service
from app.modules.incidents.enums import IncidentType
from app.modules.incidents.models import Incident, IncidentEvent
from app.modules.monitors.enums import MonitorStatus
from app.modules.monitors.models import Monitor
from app.modules.suggestions import diffing
from app.modules.suggestions import queries as suggestion_queries
from app.modules.suggestions.enums import (
    PrChecksStatus,
    PullRequestStatus,
    SuggestionStatus,
    VerificationStatus,
)
from app.modules.suggestions.models import CodeSuggestion, PullRequestProposal
from app.modules.suggestions.schemas import (
    PullRequestCreateRequest,
    PullRequestProposalRead,
    SuggestionFileDiff,
)
from app.modules.users.models import User
from app.workers.celery_app import celery_app

logger = structlog.get_logger(__name__)

_PR_LOCK_TTL_SECONDS = 180
_VERIFICATION_WINDOW_MINUTES = 60
_VERIFICATION_MIN_SAMPLES = 20
_MAX_DEPLOYMENT_WAIT_DAYS = 7


def to_pr_proposal_read(db: Session, proposal: PullRequestProposal) -> PullRequestProposalRead:
    """Serialize a PullRequestProposal row including approver name."""
    approver = db.get(User, proposal.approved_by_user_id) if proposal.approved_by_user_id else None
    return PullRequestProposalRead(
        id=proposal.id,
        code_suggestion_id=proposal.code_suggestion_id,
        status=proposal.status,
        branch_name=proposal.branch_name,
        github_pr_number=proposal.github_pr_number,
        github_pr_url=proposal.github_pr_url,
        head_sha=proposal.head_sha,
        approved_by_user_id=proposal.approved_by_user_id,
        approved_by_name=approver.full_name if approver else None,
        approved_at=proposal.approved_at,
        approved_diff_sha256=proposal.approved_diff_sha256,
        checks_status=proposal.checks_status,
        merge_commit_sha=proposal.merge_commit_sha,
        verification_status=proposal.verification_status,
        verification_deployment_id=proposal.verification_deployment_id,
        verification_window_ends_at=proposal.verification_window_ends_at,
        verification_details=dict(proposal.verification_details or {}),
        error_code=proposal.error_code,
        created_at=proposal.created_at,
    )


def approve_and_request_pr(
    db: Session,
    *,
    suggestion: CodeSuggestion,
    user: User,
    data: PullRequestCreateRequest,
    request_ctx: AuditRequestContext | None = None,
) -> tuple[PullRequestProposal, bool]:
    """Verify all PR approval preconditions and enqueue draft PR creation.

    Returns (proposal, created_now).
    """
    if not data.draft:
        raise ValidationFailedError(
            message="Pull requests must remain drafts in v1.0.",
            details={"fields": [{"field": "draft", "message": "draft must be true in v1.0."}]},
        )

    existing = suggestion_queries.get_pr_proposal_by_suggestion_id(db, suggestion_id=suggestion.id)
    if existing is not None:
        return existing, False

    if suggestion.status != SuggestionStatus.READY:
        raise ConflictError(
            code="suggestion_not_ready",
            message=f"Suggestion is '{suggestion.status.value}' and cannot create a pull request.",
        )

    incident = db.get(Incident, suggestion.incident_id)
    if incident is None:
        raise ConflictError(code="conflict", message="Parent incident not found.")

    grant_ctx = github_service.get_active_code_access_context(
        db,
        project_id=incident.project_id,
        min_scope=CodeAccessScope.READ_WRITE,
    )
    if grant_ctx is None:
        raise ForbiddenError(
            code="code_access_write_required",
            message=(
                "An active read_write source code access grant on a Code Access App repository "
                "is required to create pull requests."
            ),
        )
    _grant, repo, _inst = grant_ctx

    if data.diff_sha256 != suggestion.diff_sha256:
        raise ConflictError(
            code="diff_changed",
            message="Suggestion diff hash does not match the approved diff.",
        )

    if data.confirm_repository_full_name.strip().lower() != repo.full_name.lower():
        raise ValidationFailedError(
            message="Repository confirmation name does not match.",
            details={
                "fields": [
                    {
                        "field": "confirm_repository_full_name",
                        "message": f"Type '{repo.full_name}' to confirm.",
                    }
                ]
            },
        )

    now = utcnow()
    short_id = str(suggestion.id)[:8]
    branch_name = f"stackwatch/suggestion-{short_id}"
    details: dict[str, Any] = {}
    if data.title:
        details["requested_title"] = data.title

    proposal = PullRequestProposal(
        organization_id=suggestion.organization_id,
        code_suggestion_id=suggestion.id,
        approved_by_user_id=user.id,
        approved_at=now,
        approved_diff_sha256=data.diff_sha256,
        branch_name=branch_name,
        status=PullRequestStatus.CREATING,
        checks_status=PrChecksStatus.NONE,
        verification_status=VerificationStatus.NOT_STARTED,
        verification_details=details,
    )
    db.add(proposal)
    db.flush()

    audit_service.record(
        db,
        organization_id=suggestion.organization_id,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="pull_request.approved",
        target_type="pull_request_proposal",
        target_id=str(proposal.id),
        metadata={
            "suggestion_id": str(suggestion.id),
            "incident_id": str(suggestion.incident_id),
            "approved_diff_sha256": data.diff_sha256,
            "branch_name": branch_name,
        },
        request_ctx=request_ctx,
    )
    db.add(
        IncidentEvent(
            incident_id=suggestion.incident_id,
            kind="pr_approved",
            actor_user_id=user.id,
            data={"proposal_id": str(proposal.id), "branch_name": branch_name},
            created_at=now,
        )
    )
    db.flush()

    prop_id_str = str(proposal.id)
    after_commit(
        db,
        lambda: celery_app.send_task(
            "suggestions.create_pull_request",
            args=[prop_id_str],
            queue="analysis",
        ),
    )
    return proposal, True


def build_pr_body(
    *,
    incident: Incident,
    incident_url: str,
    approver_name: str,
    approved_at_str: str,
    suggestion: CodeSuggestion,
) -> str:
    """Build deterministic draft PR body matching 09-GITHUB-INTEGRATION §7.3."""
    conf = suggestion.confidence.value if suggestion.confidence else "low"
    risk = suggestion.risk.value if suggestion.risk else "medium"
    rationale = (suggestion.rationale or "Proposed remediation based on telemetry.").strip()
    tests = suggestion.test_suggestions or ["Add automated regression test for this scenario."]
    test_bullets = "\n".join(f"- {t}" for t in tests)
    file_bullets = (
        "\n".join(
            f"- `{f.get('path')}` (+{f.get('additions', 0)} / -{f.get('deletions', 0)})"
            for f in (suggestion.files or [])
            if isinstance(f, dict)
        )
        or "- See diff in PR files."
    )

    return (
        "## StackWatch suggested change (draft)\n\n"
        f"**Incident:** {incident.title} — {incident_url}\n"
        f"**Approved by:** {approver_name} on {approved_at_str}\n"
        f"**Confidence:** {conf} · **Risk:** {risk}\n\n"
        "### Why\n"
        f"{rationale}\n\n"
        "### Evidence\n"
        f"{file_bullets}\n\n"
        "### Suggested tests\n"
        f"{test_bullets}\n\n"
        "> ⚠️ This change was proposed by an AI system based on the evidence above "
        "and has not been executed by StackWatch.\n"
        "> Review it like any other contribution. StackWatch will never merge or deploy it.\n"
    )


def _fail_pr_proposal(
    db: Session,
    *,
    proposal: PullRequestProposal,
    suggestion: CodeSuggestion | None = None,
    error_code: str,
    mark_stale: bool = False,
) -> PullRequestProposal:
    proposal.status = PullRequestStatus.FAILED
    proposal.error_code = error_code[:60]
    if mark_stale and suggestion is not None:
        suggestion.status = SuggestionStatus.STALE
    audit_service.record(
        db,
        organization_id=proposal.organization_id,
        actor_type=ActorType.SYSTEM,
        actor_user_id=None,
        action="pull_request.failed",
        target_type="pull_request_proposal",
        target_id=str(proposal.id),
        metadata={"error_code": error_code, "suggestion_id": str(proposal.code_suggestion_id)},
    )
    db.flush()
    return proposal


def mark_pr_proposal_failed_by_id(
    db: Session,
    *,
    proposal_id: UUID,
    error_code: str,
) -> PullRequestProposal | None:
    """Persist terminal failure after Celery retries are exhausted."""
    proposal = db.get(PullRequestProposal, proposal_id)
    if proposal is None:
        return None
    suggestion = db.get(CodeSuggestion, proposal.code_suggestion_id)
    return _fail_pr_proposal(db, proposal=proposal, suggestion=suggestion, error_code=error_code)


def execute_create_pull_request(
    db: Session,
    *,
    proposal_id: UUID,
    redis_client: Redis | None = None,
) -> PullRequestProposal:
    """Idempotently verify base SHAs, push branch commit, and open a draft PR (never merge)."""
    proposal = db.get(PullRequestProposal, proposal_id)
    if proposal is None:
        raise ValueError(f"PullRequestProposal {proposal_id} not found.")
    if proposal.status in (
        PullRequestStatus.OPEN,
        PullRequestStatus.MERGED,
        PullRequestStatus.CLOSED,
    ):
        return proposal

    lock_key = f"lock:pr_proposal:{proposal_id}"
    lock_acquired = False
    if redis_client is not None:
        try:
            lock_acquired = bool(redis_client.set(lock_key, "1", ex=_PR_LOCK_TTL_SECONDS, nx=True))
            if not lock_acquired:
                return proposal
        except RedisError:
            pass

    try:
        suggestion = db.get(CodeSuggestion, proposal.code_suggestion_id)
        incident = db.get(Incident, suggestion.incident_id) if suggestion else None
        if suggestion is None or incident is None or not suggestion.files:
            return _fail_pr_proposal(
                db,
                proposal=proposal,
                suggestion=suggestion,
                error_code="suggestion_not_ready",
            )

        grant_ctx = github_service.get_active_code_access_context(
            db,
            project_id=incident.project_id,
            min_scope=CodeAccessScope.READ_WRITE,
        )
        if grant_ctx is None:
            return _fail_pr_proposal(
                db,
                proposal=proposal,
                suggestion=suggestion,
                error_code="code_access_write_required",
            )
        _grant, repo, inst = grant_ctx

        gh = GitHubClient(GithubAppKind.CODE_ACCESS)
        write_token = gh.mint_write_token(inst.github_installation_id, repo.full_name)
        head_sha = gh.get_branch_head_sha(
            inst.github_installation_id,
            repo.full_name,
            repo.default_branch,
            redis_client=redis_client,
        )

        # Verify each changed file still matches its original content SHA on default branch head.
        parsed_diffs = [SuggestionFileDiff.model_validate(item) for item in suggestion.files]
        updated_contents: dict[str, str] = {}
        for file_diff in parsed_diffs:
            fetched = gh.get_file_content(
                inst.github_installation_id,
                repo.full_name,
                file_diff.path,
                head_sha,
                redis_client=redis_client,
            )
            if fetched is None:
                return _fail_pr_proposal(
                    db,
                    proposal=proposal,
                    suggestion=suggestion,
                    error_code="base_changed",
                    mark_stale=True,
                )
            base_text, current_sha = fetched
            if current_sha != file_diff.original_content_sha:
                return _fail_pr_proposal(
                    db,
                    proposal=proposal,
                    suggestion=suggestion,
                    error_code="base_changed",
                    mark_stale=True,
                )
            updated_contents[file_diff.path] = diffing.apply_file_diff_hunks(base_text, file_diff)

        short_id = str(suggestion.id)[:8]
        existing_ref = gh.get_git_ref(write_token, repo.full_name, proposal.branch_name)
        branch_sha: str | None = None
        if existing_ref is not None:
            obj = existing_ref.get("object")
            ref_sha = str(obj.get("sha") if isinstance(obj, dict) else "")
            if ref_sha == head_sha:
                branch_sha = ref_sha
            elif ref_sha:
                commit_info = gh.get_git_commit(write_token, repo.full_name, ref_sha)
                if f"StackWatch suggestion {short_id}" in str(commit_info.get("message") or ""):
                    branch_sha = ref_sha
                else:
                    return _fail_pr_proposal(
                        db,
                        proposal=proposal,
                        suggestion=suggestion,
                        error_code="branch_exists",
                    )
        else:
            branch_sha = gh.create_branch_ref(
                write_token, repo.full_name, proposal.branch_name, head_sha
            )

        commit_sha = branch_sha or head_sha
        if branch_sha == head_sha:
            base_commit = gh.get_git_commit(write_token, repo.full_name, head_sha)
            tree_obj = base_commit.get("tree")
            base_tree_sha = str(tree_obj["sha"]) if isinstance(tree_obj, dict) else head_sha

            tree_entries: list[dict[str, str]] = []
            for path, new_text in updated_contents.items():
                blob_sha = gh.create_blob(write_token, repo.full_name, new_text)
                tree_entries.append(
                    {"path": path, "mode": "100644", "type": "blob", "sha": blob_sha}
                )

            new_tree_sha = gh.create_tree(
                write_token,
                repo.full_name,
                base_tree_sha=base_tree_sha,
                entries=tree_entries,
            )
            short_title = (
                str((proposal.verification_details or {}).get("requested_title") or "")
                or (suggestion.rationale or "apply suggested fix").splitlines()[0]
            )[:72]
            commit_msg = f"fix: {short_title} (StackWatch suggestion {short_id})"
            commit_sha = gh.create_commit(
                write_token,
                repo.full_name,
                message=commit_msg,
                tree_sha=new_tree_sha,
                parents=[head_sha],
            )
            gh.update_branch_ref(write_token, repo.full_name, proposal.branch_name, commit_sha)

        existing_prs = gh.list_pull_requests(
            write_token, repo.full_name, head_branch=proposal.branch_name
        )
        if existing_prs:
            pr_obj = existing_prs[0]
        else:
            settings = get_settings()
            approver = (
                db.get(User, proposal.approved_by_user_id) if proposal.approved_by_user_id else None
            )
            pr_title = (
                str((proposal.verification_details or {}).get("requested_title") or "")
                or f"fix: {incident.title[:70]}"
            )[:120]
            inc_url = f"{settings.public_app_url.rstrip('/')}/o/workspace/incidents/{incident.id}"
            pr_body = build_pr_body(
                incident=incident,
                incident_url=inc_url,
                approver_name=approver.full_name if approver else "StackWatch Admin",
                approved_at_str=format_iso_utc(proposal.approved_at),
                suggestion=suggestion,
            )
            pr_obj = gh.create_pull_request(
                write_token,
                repo.full_name,
                title=pr_title,
                head=proposal.branch_name,
                base=repo.default_branch,
                body=pr_body,
            )

        pr_head_obj = pr_obj.get("head")
        pr_head_sha = (
            str(pr_head_obj.get("sha"))
            if isinstance(pr_head_obj, dict) and pr_head_obj.get("sha")
            else commit_sha
        )
        proposal.github_pr_number = int(pr_obj["number"])
        proposal.github_pr_url = str(pr_obj.get("html_url") or "")[:500]
        proposal.head_sha = pr_head_sha[:40]
        proposal.status = PullRequestStatus.OPEN
        proposal.verification_status = VerificationStatus.PENDING
        proposal.error_code = None
        suggestion.status = SuggestionStatus.PR_CREATED
        db.flush()

        audit_service.record(
            db,
            organization_id=proposal.organization_id,
            actor_type=ActorType.SYSTEM,
            actor_user_id=None,
            action="pull_request.created",
            target_type="pull_request_proposal",
            target_id=str(proposal.id),
            metadata={
                "github_pr_number": proposal.github_pr_number,
                "approved_diff_sha256": proposal.approved_diff_sha256,
                "branch_name": proposal.branch_name,
            },
        )
        db.add(
            IncidentEvent(
                incident_id=incident.id,
                kind="pr_created",
                actor_user_id=None,
                data={
                    "proposal_id": str(proposal.id),
                    "github_pr_number": proposal.github_pr_number,
                    "github_pr_url": proposal.github_pr_url,
                },
                created_at=utcnow(),
            )
        )
        db.flush()

        monitor = db.get(Monitor, incident.monitor_id) if incident.monitor_id else None
        incidents_service.schedule_incident_notification(
            db,
            incident=incident,
            event_type="pull_request.created",
            dedup_key=f"pull_request.created:{proposal.id}",
            monitor_name=monitor.name if monitor else "Project",
            summary_override=f"Draft PR #{proposal.github_pr_number} opened for {repo.full_name}.",
        )
        return proposal
    except ExternalServiceError:
        raise
    finally:
        if lock_acquired and redis_client is not None:
            with contextlib.suppress(RedisError):
                redis_client.delete(lock_key)


def _aggregate_checks_status(checks_map: dict[str, str]) -> PrChecksStatus:
    if not checks_map:
        return PrChecksStatus.NONE
    values = list(checks_map.values())
    if any(v in ("failure", "timed_out", "action_required", "cancelled", "error") for v in values):
        return PrChecksStatus.FAILURE
    if any(v in ("queued", "in_progress", "pending") for v in values):
        return PrChecksStatus.PENDING
    return PrChecksStatus.SUCCESS


def process_suggestions_webhook_event(
    db: Session,
    delivery_id: str,
    *,
    redis_client: Redis | None = None,
) -> str:
    """Process pull_request, check_suite, check_run, and status webhooks from Code Access App."""
    delivery = github_queries.get_webhook_delivery_by_id(db, delivery_id)
    if delivery is None:
        return "missing"

    now = utcnow()
    payload = delivery.payload if isinstance(delivery.payload, dict) else {}
    repo_obj = payload.get("repository")
    if not isinstance(repo_obj, dict) or not isinstance(repo_obj.get("id"), int):
        delivery.status = WebhookDeliveryStatus.IGNORED
        delivery.processed_at = now
        return delivery.status.value

    inst = (
        github_queries.get_installation_by_external_id(
            db,
            app_kind=delivery.app_kind,
            github_installation_id=delivery.github_installation_id,
        )
        if delivery.github_installation_id is not None
        else None
    )
    if inst is None or inst.removed_at is not None:
        delivery.status = WebhookDeliveryStatus.IGNORED
        delivery.processed_at = now
        return delivery.status.value

    repo = db.scalar(
        select(Repository).where(
            Repository.organization_id == inst.organization_id,
            Repository.github_repo_id == int(repo_obj["id"]),
        )
    )
    if repo is None:
        delivery.status = WebhookDeliveryStatus.IGNORED
        delivery.processed_at = now
        return delivery.status.value

    event = delivery.event
    action = delivery.action
    matched = 0

    if event == "pull_request":
        pr_obj = payload.get("pull_request")
        if isinstance(pr_obj, dict) and isinstance(pr_obj.get("number"), int):
            proposals = suggestion_queries.list_pr_proposals_for_repo_pr(
                db, repository_id=repo.id, github_pr_number=int(pr_obj["number"])
            )
            head_obj = pr_obj.get("head")
            head_sha = (
                str(head_obj["sha"])[:40]
                if isinstance(head_obj, dict) and head_obj.get("sha")
                else None
            )
            for proposal in proposals:
                matched += 1
                if head_sha:
                    proposal.head_sha = head_sha
                if action == "closed":
                    if pr_obj.get("merged") is True:
                        proposal.status = PullRequestStatus.MERGED
                        if proposal.verification_status == VerificationStatus.NOT_STARTED:
                            proposal.verification_status = VerificationStatus.PENDING
                        proposal.merge_commit_sha = (
                            str(pr_obj["merge_commit_sha"])[:40]
                            if pr_obj.get("merge_commit_sha")
                            else proposal.head_sha
                        )
                        suggestion = db.get(CodeSuggestion, proposal.code_suggestion_id)
                        if suggestion is not None:
                            db.add(
                                IncidentEvent(
                                    incident_id=suggestion.incident_id,
                                    kind="pr_merged",
                                    actor_user_id=None,
                                    data={
                                        "proposal_id": str(proposal.id),
                                        "merge_commit_sha": proposal.merge_commit_sha,
                                    },
                                    created_at=now,
                                )
                            )
                        db.flush()
                        match_merged_proposal_to_deployments(
                            db, proposal=proposal, redis_client=redis_client
                        )
                    else:
                        proposal.status = PullRequestStatus.CLOSED
                        proposal.verification_status = VerificationStatus.INCONCLUSIVE
                        proposal.verification_details = {
                            **dict(proposal.verification_details or {}),
                            "reason": "pr_closed_unmerged",
                        }
                elif action == "reopened":
                    proposal.status = PullRequestStatus.OPEN
                    proposal.verification_status = VerificationStatus.NOT_STARTED

    elif event in ("check_suite", "check_run", "status"):
        head_sha = None
        check_name = event
        check_state = "pending"

        if event == "check_suite" and isinstance(payload.get("check_suite"), dict):
            cs = payload["check_suite"]
            head_sha = str(cs.get("head_sha") or "")[:40] or None
            check_name = "check_suite"
            check_state = (
                str(cs.get("conclusion") or "success")
                if cs.get("status") == "completed"
                else str(cs.get("status") or "pending")
            )
        elif event == "check_run" and isinstance(payload.get("check_run"), dict):
            cr = payload["check_run"]
            head_sha = str(cr.get("head_sha") or "")[:40] or None
            check_name = f"check_run:{cr.get('name') or 'ci'}"
            check_state = (
                str(cr.get("conclusion") or "success")
                if cr.get("status") == "completed"
                else str(cr.get("status") or "pending")
            )
        elif event == "status":
            head_sha = str(payload.get("sha") or "")[:40] or None
            check_name = f"status:{payload.get('context') or 'ci'}"
            check_state = str(payload.get("state") or "pending").lower()

        if head_sha:
            for proposal in suggestion_queries.list_pr_proposals_by_head_sha(
                db, repository_id=repo.id, head_sha=head_sha
            ):
                matched += 1
                details = dict(proposal.verification_details or {})
                checks_map = dict(details.get("checks") or {})
                checks_map[check_name] = check_state.lower()
                details["checks"] = checks_map
                proposal.verification_details = details
                proposal.checks_status = _aggregate_checks_status(checks_map)

    delivery.status = (
        WebhookDeliveryStatus.PROCESSED if matched > 0 else WebhookDeliveryStatus.IGNORED
    )
    delivery.processed_at = now
    db.flush()
    return delivery.status.value


def _deployment_contains_merge_commit(
    db: Session,
    *,
    deployment: Deployment,
    merge_commit_sha: str,
    repo: Repository | None,
    redis_client: Redis | None = None,
) -> bool:
    if not deployment.commit_sha:
        return False
    if deployment.commit_sha == merge_commit_sha:
        return True
    if repo is None or repo.code_installation_id is None:
        return False
    inst = github_github_inst(db, repo.code_installation_id)
    if inst is None or inst.removed_at is not None or inst.suspended_at is not None:
        return False
    compare = GitHubClient(GithubAppKind.CODE_ACCESS).compare_commits(
        inst.github_installation_id,
        repo.full_name,
        merge_commit_sha,
        deployment.commit_sha,
        redis_client=redis_client,
    )
    return str(compare.get("status") or "") in ("ahead", "identical")


def github_github_inst(db: Session, installation_id: UUID) -> Any:
    from app.modules.github.models import GithubInstallation

    return db.get(GithubInstallation, installation_id)


def match_merged_proposal_to_deployments(
    db: Session,
    *,
    proposal: PullRequestProposal,
    redis_client: Redis | None = None,
) -> bool:
    """Link a merged proposal to the earliest succeeding deployment containing its merge commit."""
    if not proposal.merge_commit_sha or proposal.verification_deployment_id is not None:
        return False
    suggestion = db.get(CodeSuggestion, proposal.code_suggestion_id)
    incident = db.get(Incident, suggestion.incident_id) if suggestion else None
    if suggestion is None or incident is None:
        return False
    repo = db.get(Repository, suggestion.repository_id)

    deployments = list(
        db.scalars(
            select(Deployment)
            .where(
                Deployment.project_id == incident.project_id,
                Deployment.status == DeploymentStatus.SUCCESS,
                Deployment.finished_at.is_not(None),
                Deployment.finished_at >= proposal.approved_at,
            )
            .order_by(Deployment.finished_at.asc())
            .limit(20)
        ).all()
    )
    for dep in deployments:
        if dep.finished_at is not None and _deployment_contains_merge_commit(
            db,
            deployment=dep,
            merge_commit_sha=proposal.merge_commit_sha,
            repo=repo,
            redis_client=redis_client,
        ):
            proposal.verification_deployment_id = dep.id
            proposal.verification_window_ends_at = dep.finished_at + timedelta(
                minutes=_VERIFICATION_WINDOW_MINUTES
            )
            db.flush()
            return True
    return False


def match_deployment_to_merged_prs(
    db: Session,
    *,
    deployment_id: UUID,
    redis_client: Redis | None = None,
) -> int:
    """Check if a newly succeeded deployment contains any pending merged PR proposals."""
    dep = db.get(Deployment, deployment_id)
    if dep is None or dep.status != DeploymentStatus.SUCCESS or dep.finished_at is None:
        return 0
    matched = 0
    for proposal in suggestion_queries.list_merged_proposals_awaiting_deployment(
        db, project_id=dep.project_id
    ):
        suggestion = db.get(CodeSuggestion, proposal.code_suggestion_id)
        incident = db.get(Incident, suggestion.incident_id) if suggestion else None
        if suggestion is None or incident is None or incident.project_id != dep.project_id:
            continue
        if dep.finished_at < proposal.approved_at:
            continue
        repo = db.get(Repository, suggestion.repository_id)
        if proposal.merge_commit_sha is None:
            continue
        if _deployment_contains_merge_commit(
            db,
            deployment=dep,
            merge_commit_sha=proposal.merge_commit_sha,
            repo=repo,
            redis_client=redis_client,
        ):
            proposal.verification_deployment_id = dep.id
            proposal.verification_window_ends_at = dep.finished_at + timedelta(
                minutes=_VERIFICATION_WINDOW_MINUTES
            )
            db.flush()
            matched += 1
    return matched


def evaluate_verification(db: Session, *, proposal: PullRequestProposal) -> PullRequestProposal:
    """Evaluate post-deployment live checks over T_fix -> T_fix + 60 min."""
    suggestion = db.get(CodeSuggestion, proposal.code_suggestion_id)
    incident = db.get(Incident, suggestion.incident_id) if suggestion else None
    dep = (
        db.get(Deployment, proposal.verification_deployment_id)
        if proposal.verification_deployment_id
        else None
    )
    if suggestion is None or incident is None or dep is None or dep.finished_at is None:
        proposal.verification_status = VerificationStatus.INCONCLUSIVE
        proposal.verification_details = {
            **dict(proposal.verification_details or {}),
            "reason": "missing_deployment_or_incident",
        }
        db.flush()
        return proposal

    win_start = dep.finished_at
    win_end = proposal.verification_window_ends_at or (
        win_start + timedelta(minutes=_VERIFICATION_WINDOW_MINUTES)
    )

    if incident.monitor_id is not None:
        target_monitors = [m for m in [db.get(Monitor, incident.monitor_id)] if m is not None]
    else:
        target_monitors = list(
            db.scalars(
                select(Monitor).where(
                    Monitor.project_id == incident.project_id,
                    Monitor.status == MonitorStatus.ACTIVE,
                    Monitor.deleted_at.is_(None),
                )
            ).all()
        )

    if not target_monitors:
        proposal.verification_status = VerificationStatus.INCONCLUSIVE
        proposal.verification_details = {
            **dict(proposal.verification_details or {}),
            "reason": "no_active_monitors",
        }
        db.flush()
        return proposal

    per_monitor: list[dict[str, Any]] = []
    any_insufficient = False
    any_failed = False

    for monitor in target_monitors:
        window_stats = comparisons_service.compute_window_stats(
            db, monitor_id=monitor.id, start=win_start, end=win_end
        )
        baseline = comparisons_service.compute_window_stats(
            db,
            monitor_id=monitor.id,
            start=incident.opened_at - timedelta(days=7),
            end=incident.opened_at,
        )
        down_incidents = db.scalar(
            select(Incident.id)
            .where(
                Incident.monitor_id == monitor.id,
                Incident.type == IncidentType.MONITOR_DOWN,
                Incident.opened_at >= win_start,
                Incident.opened_at <= win_end,
            )
            .limit(1)
        )

        entry: dict[str, Any] = {
            "monitor_id": str(monitor.id),
            "monitor_name": monitor.name,
            "samples": window_stats.samples,
            "error_rate": window_stats.error_rate,
            "p95_ms": window_stats.p95_ms,
            "baseline_error_rate": baseline.error_rate,
            "baseline_p95_ms": baseline.p95_ms,
            "down_incident_opened": down_incidents is not None,
        }
        per_monitor.append(entry)

        if window_stats.samples < _VERIFICATION_MIN_SAMPLES:
            any_insufficient = True
            continue

        err_ok = window_stats.error_rate <= (baseline.error_rate + 0.01)
        p95_ok = (
            window_stats.p95_ms is None
            or baseline.p95_ms is None
            or window_stats.p95_ms <= (1.2 * baseline.p95_ms)
        )
        if down_incidents is not None or not err_ok or not p95_ok:
            any_failed = True

    if any_failed:
        final_status = VerificationStatus.NOT_VERIFIED
        reason = "post_fix_window_unhealthy"
    elif any_insufficient:
        final_status = VerificationStatus.INCONCLUSIVE
        reason = "insufficient_samples"
    else:
        final_status = VerificationStatus.VERIFIED
        reason = "post_fix_window_healthy"

    proposal.verification_status = final_status
    proposal.verification_details = {
        **dict(proposal.verification_details or {}),
        "reason": reason,
        "window_start": format_iso_utc(win_start),
        "window_end": format_iso_utc(win_end),
        "monitors": per_monitor,
    }
    db.flush()

    db.add(
        IncidentEvent(
            incident_id=incident.id,
            kind="pr_verified",
            actor_user_id=None,
            data={
                "proposal_id": str(proposal.id),
                "verification_status": final_status.value,
                "reason": reason,
            },
            created_at=utcnow(),
        )
    )
    db.flush()
    return proposal


def dispatch_due_verifications(db: Session) -> dict[str, int]:
    """Evaluate matured fix verification windows and mark >7d unmatched merges inconclusive."""
    now = utcnow()
    evaluated = 0
    for proposal in suggestion_queries.list_due_verifications(db, now=now):
        evaluate_verification(db, proposal=proposal)
        evaluated += 1

    expired = 0
    cutoff = now - timedelta(days=_MAX_DEPLOYMENT_WAIT_DAYS)
    for stale in suggestion_queries.list_stale_unmatched_merged_proposals(db, cutoff=cutoff):
        stale.verification_status = VerificationStatus.INCONCLUSIVE
        stale.verification_details = {
            **dict(stale.verification_details or {}),
            "reason": "no_deployment_within_7_days",
        }
        expired += 1
    db.flush()
    return {"evaluated": evaluated, "expired": expired}
