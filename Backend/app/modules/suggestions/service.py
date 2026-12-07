"""Code suggestion generation, validation, rejection, and serialization service."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import structlog
from redis import Redis
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import after_commit
from app.core.errors import (
    ConflictError,
    ExternalServiceError,
    ForbiddenError,
    RateLimitedError,
    ValidationFailedError,
)
from app.core.redaction import is_forbidden_repo_path, normalize_repo_path, redact_text
from app.core.time import utcnow
from app.modules.ai.enums import JobStatus
from app.modules.ai.models import AiAnalysis
from app.modules.ai.prompts.code_fix_v1 import (
    FIX_SYSTEM_PROMPT,
    PROMPT_VERSION,
    build_fix_user_prompt,
)
from app.modules.ai.providers.base import (
    LLMInvalidOutputError,
    LLMProvider,
    LLMProviderNonRetryableError,
    Message,
    get_llm_provider,
)
from app.modules.ai.schemas import CodeSuggestionOutput, Hypothesis, RootCauseAnalysis
from app.modules.audit import service as audit_service
from app.modules.audit.enums import ActorType
from app.modules.audit.schemas import AuditRequestContext
from app.modules.deployments.models import Deployment
from app.modules.github import service as github_service
from app.modules.github.client import GitHubClient
from app.modules.github.enums import CodeAccessScope, GithubAppKind
from app.modules.github.models import Repository
from app.modules.incidents.models import Incident, IncidentEvent
from app.modules.organizations import queries as org_queries
from app.modules.suggestions import diffing
from app.modules.suggestions import queries as suggestion_queries
from app.modules.suggestions.enums import RiskLevel, SuggestionStatus
from app.modules.suggestions.models import CodeSuggestion
from app.modules.suggestions.policy import MAX_CHANGED_FILES, PolicyViolationError
from app.modules.suggestions.schemas import (
    CodeSuggestionRead,
    CodeSuggestionSummaryRead,
    SuggestionFileDiff,
    SuggestionRepositoryRef,
)
from app.modules.users.models import User
from app.workers.celery_app import celery_app

logger = structlog.get_logger(__name__)
_ = PROMPT_VERSION


def _utc_day_bounds(now: datetime) -> tuple[datetime, int]:
    day_start = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    next_midnight = day_start + timedelta(days=1)
    seconds_until_reset = max(1, int((next_midnight - now).total_seconds()))
    return day_start, seconds_until_reset


def to_suggestion_summary_read(suggestion: CodeSuggestion) -> CodeSuggestionSummaryRead:
    """Serialize a CodeSuggestion row into compact summary representation."""
    return CodeSuggestionSummaryRead(
        id=suggestion.id,
        incident_id=suggestion.incident_id,
        analysis_id=suggestion.analysis_id,
        hypothesis_index=suggestion.hypothesis_index,
        status=suggestion.status,
        risk=suggestion.risk,
        confidence=suggestion.confidence,
        failure_reason=suggestion.failure_reason,
        created_at=suggestion.created_at,
    )


def to_suggestion_read(
    db: Session,
    suggestion: CodeSuggestion,
    *,
    repo: Repository | None = None,
) -> CodeSuggestionRead:
    """Serialize a CodeSuggestion row including parsed diff hunks and repository reference."""
    resolved_repo = repo or db.get(Repository, suggestion.repository_id)
    repo_ref = (
        SuggestionRepositoryRef(
            id=resolved_repo.id,
            full_name=resolved_repo.full_name,
            default_branch=resolved_repo.default_branch,
            html_url=resolved_repo.html_url,
        )
        if resolved_repo is not None
        else SuggestionRepositoryRef(
            id=suggestion.repository_id,
            full_name="unknown/repository",
            default_branch="main",
            html_url="https://github.com",
        )
    )
    parsed_files = [
        SuggestionFileDiff.model_validate(item)
        for item in (suggestion.files or [])
        if isinstance(item, dict)
    ]
    return CodeSuggestionRead(
        id=suggestion.id,
        incident_id=suggestion.incident_id,
        analysis_id=suggestion.analysis_id,
        repository=repo_ref,
        hypothesis_index=suggestion.hypothesis_index,
        status=suggestion.status,
        base_sha=suggestion.base_sha,
        files=parsed_files,
        unified_diff=suggestion.unified_diff,
        diff_sha256=suggestion.diff_sha256,
        rationale=suggestion.rationale,
        risk=suggestion.risk,
        confidence=suggestion.confidence,
        test_suggestions=list(suggestion.test_suggestions or []),
        failure_reason=suggestion.failure_reason,
        created_at=suggestion.created_at,
    )


def _hypothesis_is_code_eligible(
    hypothesis: Hypothesis,
    evidence_items: list[dict[str, Any]],
) -> bool:
    if hypothesis.relates_to_code:
        return True
    ev_kinds = {
        str(item["id"]): str(item.get("kind") or "")
        for item in evidence_items
        if isinstance(item, dict) and "id" in item
    }
    return any(
        ev_kinds.get(eid) in ("diff_patch", "source_file") for eid in hypothesis.evidence_ids
    )


def request_code_suggestion(
    db: Session,
    *,
    analysis: AiAnalysis,
    user: User,
    hypothesis_index: int,
    redis_client: Redis | None = None,
    request_ctx: AuditRequestContext | None = None,
) -> CodeSuggestion:
    """Validate preconditions, pin base_sha, insert generating row, and enqueue Celery task."""
    settings = get_settings()
    if not settings.ai_enabled or not settings.feature_code_suggestions:
        raise ForbiddenError(
            code="ai_disabled",
            message="AI code suggestions are disabled for this StackWatch instance.",
        )

    if analysis.status != JobStatus.COMPLETED or analysis.result is None:
        raise ConflictError(
            code="conflict",
            message="Code suggestions require a completed AI analysis.",
        )

    incident = db.get(Incident, analysis.incident_id)
    if incident is None:
        raise ConflictError(code="conflict", message="Parent incident not found.")

    grant_ctx = github_service.get_active_code_access_context(
        db,
        project_id=incident.project_id,
        min_scope=CodeAccessScope.READ,
    )
    if grant_ctx is None:
        raise ForbiddenError(
            code="code_access_required",
            message=(
                "An active source code access grant on a Code Access App repository "
                "is required to generate code suggestions."
            ),
        )
    _grant, repo, inst = grant_ctx

    parsed_rca = RootCauseAnalysis.model_validate(analysis.result)
    if hypothesis_index < 0 or hypothesis_index >= len(parsed_rca.hypotheses):
        raise ValidationFailedError(
            message="Selected hypothesis index is out of range.",
            details={
                "fields": [{"field": "hypothesis_index", "message": "Invalid hypothesis index."}]
            },
        )
    hypothesis = parsed_rca.hypotheses[hypothesis_index]
    raw_evidence = analysis.evidence or []
    if not _hypothesis_is_code_eligible(hypothesis, raw_evidence):
        raise ValidationFailedError(
            message="Selected hypothesis does not reference source code or deployment diffs.",
            details={
                "fields": [
                    {
                        "field": "hypothesis_index",
                        "message": "Hypothesis is not code-related.",
                    }
                ]
            },
        )

    now = utcnow()
    day_start, retry_after = _utc_day_bounds(now)
    daily_limit = org_queries.get_org_resource_limit(
        db,
        organization_id=incident.organization_id,
        limit_key="code_suggestions_per_day",
        default_value=settings.ai_daily_suggestion_limit_per_org,
    )
    used_today = suggestion_queries.count_org_suggestions_since(
        db,
        organization_id=incident.organization_id,
        since=day_start,
    )
    if used_today >= daily_limit:
        raise RateLimitedError(
            retry_after=retry_after,
            code="daily_limit_reached",
            message=(
                f"Daily code suggestion limit reached ({daily_limit}/{daily_limit}). "
                "Resets at 00:00 UTC."
            ),
        )

    gh_client = GitHubClient(GithubAppKind.CODE_ACCESS)
    base_sha = gh_client.get_branch_head_sha(
        inst.github_installation_id,
        repo.full_name,
        repo.default_branch,
        redis_client=redis_client,
    )

    suggestion = CodeSuggestion(
        organization_id=incident.organization_id,
        analysis_id=analysis.id,
        incident_id=incident.id,
        repository_id=repo.id,
        hypothesis_index=hypothesis_index,
        status=SuggestionStatus.GENERATING,
        base_sha=base_sha[:40],
        requested_by_user_id=user.id,
    )
    db.add(suggestion)
    db.flush()

    audit_service.record(
        db,
        organization_id=incident.organization_id,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="code_suggestion.requested",
        target_type="code_suggestion",
        target_id=str(suggestion.id),
        metadata={
            "analysis_id": str(analysis.id),
            "incident_id": str(incident.id),
            "hypothesis_index": hypothesis_index,
            "base_sha": base_sha[:40],
        },
        request_ctx=request_ctx,
    )

    sug_id_str = str(suggestion.id)
    after_commit(
        db,
        lambda: celery_app.send_task(
            "suggestions.generate",
            args=[sug_id_str],
            queue="analysis",
        ),
    )
    return suggestion


def _collect_candidate_paths(
    db: Session,
    *,
    incident: Incident,
    analysis: AiAnalysis,
    hypothesis: Hypothesis,
    repo: Repository,
    gh_installation_id: int,
    redis_client: Redis | None,
) -> list[str]:
    candidates: list[str] = []
    seen: set[str] = set()

    def _add_path(raw_path: object) -> None:
        if not isinstance(raw_path, str):
            return
        norm = normalize_repo_path(raw_path)
        if norm is None or is_forbidden_repo_path(norm) or norm in seen:
            return
        seen.add(norm)
        candidates.append(norm)

    evidence_by_id = {
        str(item["id"]): item
        for item in (analysis.evidence or [])
        if isinstance(item, dict) and "id" in item
    }

    # 1. Hypothesis-cited source_file & diff_patch items
    for eid in hypothesis.evidence_ids:
        item = evidence_by_id.get(eid)
        if not item:
            continue
        kind = item.get("kind")
        data_obj = item.get("data") or {}
        if not isinstance(data_obj, dict):
            continue
        if kind == "source_file":
            _add_path(data_obj.get("path"))
        elif kind == "diff_patch":
            for p_entry in data_obj.get("patches") or []:
                if isinstance(p_entry, dict):
                    _add_path(p_entry.get("path"))

    # 2. Other diff_summary / diff_patch / source_file items from the analysis
    for item in analysis.evidence or []:
        if not isinstance(item, dict):
            continue
        kind = item.get("kind")
        data_obj = item.get("data") or {}
        if not isinstance(data_obj, dict):
            continue
        if kind == "diff_summary":
            for f_entry in data_obj.get("files") or []:
                if isinstance(f_entry, dict):
                    _add_path(f_entry.get("path"))
        elif kind == "diff_patch":
            for p_entry in data_obj.get("patches") or []:
                if isinstance(p_entry, dict):
                    _add_path(p_entry.get("path"))
        elif kind == "source_file":
            _add_path(data_obj.get("path"))

    # 3. Fallback: compare suspected deployment vs previous deployment via GitHub API
    if not candidates and incident.deployment_id:
        suspected = db.get(Deployment, incident.deployment_id)
        if suspected and suspected.commit_sha:
            prev = db.scalar(
                select(Deployment)
                .where(
                    Deployment.project_id == incident.project_id,
                    Deployment.id != suspected.id,
                    Deployment.commit_sha.is_not(None),
                    Deployment.started_at < suspected.started_at,
                )
                .order_by(Deployment.started_at.desc())
                .limit(1)
            )
            if prev and prev.commit_sha and prev.commit_sha != suspected.commit_sha:
                compare_data = GitHubClient(GithubAppKind.CODE_ACCESS).compare_commits(
                    gh_installation_id,
                    repo.full_name,
                    prev.commit_sha,
                    suspected.commit_sha,
                    redis_client=redis_client,
                )
                for f_entry in compare_data.get("files") or []:
                    if isinstance(f_entry, dict):
                        _add_path(f_entry.get("filename"))

    return candidates[:MAX_CHANGED_FILES]


def _mark_suggestion_failed(
    db: Session,
    suggestion: CodeSuggestion,
    *,
    reason: str,
) -> CodeSuggestion:
    suggestion.status = SuggestionStatus.FAILED
    suggestion.failure_reason = reason[:60]
    db.flush()
    return suggestion


def mark_suggestion_failed_by_id(
    db: Session,
    *,
    suggestion_id: UUID,
    reason: str,
) -> CodeSuggestion | None:
    """Persist terminal failure reason on a CodeSuggestion row."""
    suggestion = db.get(CodeSuggestion, suggestion_id)
    if suggestion is None:
        return None
    return _mark_suggestion_failed(db, suggestion, reason=reason)


def generate_code_suggestion(
    db: Session,
    *,
    suggestion_id: UUID,
    provider_override: LLMProvider | None = None,
    redis_client: Redis | None = None,
) -> CodeSuggestion:
    """Fetch candidate files at pinned base_sha, prompt fix-1.0, enforce policy & build diff."""
    suggestion = db.get(CodeSuggestion, suggestion_id)
    if suggestion is None:
        raise ValueError(f"CodeSuggestion {suggestion_id} not found.")

    analysis = db.get(AiAnalysis, suggestion.analysis_id)
    incident = db.get(Incident, suggestion.incident_id)
    if analysis is None or incident is None or analysis.result is None:
        return _mark_suggestion_failed(db, suggestion, reason="validation_failed")

    grant_ctx = github_service.get_active_code_access_context(
        db,
        project_id=incident.project_id,
        min_scope=CodeAccessScope.READ,
    )
    if grant_ctx is None:
        return _mark_suggestion_failed(db, suggestion, reason="code_access_required")
    _grant, repo, inst = grant_ctx

    parsed_rca = RootCauseAnalysis.model_validate(analysis.result)
    if suggestion.hypothesis_index < 0 or suggestion.hypothesis_index >= len(parsed_rca.hypotheses):
        return _mark_suggestion_failed(db, suggestion, reason="validation_failed")
    hypothesis = parsed_rca.hypotheses[suggestion.hypothesis_index]

    candidate_paths = _collect_candidate_paths(
        db,
        incident=incident,
        analysis=analysis,
        hypothesis=hypothesis,
        repo=repo,
        gh_installation_id=inst.github_installation_id,
        redis_client=redis_client,
    )
    if not candidate_paths:
        return _mark_suggestion_failed(db, suggestion, reason="no_candidate_files")

    gh_client = GitHubClient(GithubAppKind.CODE_ACCESS)
    fetched_files: dict[str, tuple[str, str]] = {}
    for path in candidate_paths:
        fetched = gh_client.get_file_content(
            inst.github_installation_id,
            repo.full_name,
            path,
            suggestion.base_sha,
            redis_client=redis_client,
        )
        if fetched is not None:
            fetched_files[path] = fetched

    if not fetched_files:
        return _mark_suggestion_failed(db, suggestion, reason="no_candidate_files")

    settings = get_settings()
    try:
        provider = provider_override or get_llm_provider(settings)
    except LLMProviderNonRetryableError:
        return _mark_suggestion_failed(db, suggestion, reason="provider_error")

    user_prompt = build_fix_user_prompt(
        incident_title=incident.title,
        hypothesis=hypothesis,
        candidate_files={p: txt for p, (txt, _sha) in fetched_files.items()},
    )
    messages: list[Message] = [Message(role="user", content=user_prompt)]
    llm_result = None
    for attempt in range(2):
        try:
            llm_result = provider.generate_structured(
                system=FIX_SYSTEM_PROMPT,
                messages=messages,
                schema=CodeSuggestionOutput,
                max_output_tokens=settings.llm_max_output_tokens,
                timeout_s=float(settings.llm_timeout_seconds),
            )
            break
        except LLMInvalidOutputError as exc:
            if attempt == 0:
                messages.append(Message(role="assistant", content=exc.raw_text or "{}"))
                messages.append(
                    Message(
                        role="user",
                        content=(
                            "Your previous output failed JSON/schema validation: "
                            f"{str(exc)[:500]}. "
                            "Return ONLY corrected JSON matching CodeSuggestionOutput."
                        ),
                    )
                )
                continue
            return _mark_suggestion_failed(db, suggestion, reason="validation_failed")
        except LLMProviderNonRetryableError:
            return _mark_suggestion_failed(db, suggestion, reason="provider_error")
        except ExternalServiceError:
            raise

    if llm_result is None:
        return _mark_suggestion_failed(db, suggestion, reason="validation_failed")

    output = llm_result.parsed
    try:
        built = diffing.build_suggestion_diff(output.changes, fetched_files)
    except PolicyViolationError as exc:
        return _mark_suggestion_failed(db, suggestion, reason=exc.reason)

    clamped_confidence = diffing.clamp_confidence(output.confidence, hypothesis.confidence)
    suggestion.status = SuggestionStatus.READY
    suggestion.files = [f.model_dump(mode="json") for f in built.files]
    suggestion.unified_diff = built.unified_diff
    suggestion.diff_sha256 = built.diff_sha256
    suggestion.rationale = redact_text(output.rationale)
    suggestion.risk = RiskLevel(output.risk)
    suggestion.confidence = clamped_confidence
    suggestion.test_suggestions = [redact_text(t) for t in output.test_suggestions][:6]
    suggestion.failure_reason = None
    db.flush()

    db.add(
        IncidentEvent(
            incident_id=incident.id,
            kind="suggestion_generated",
            actor_user_id=None,
            data={
                "suggestion_id": str(suggestion.id),
                "risk": suggestion.risk.value,
                "confidence": clamped_confidence.value,
            },
            created_at=utcnow(),
        )
    )
    db.flush()
    return suggestion


def reject_code_suggestion(
    db: Session,
    *,
    suggestion: CodeSuggestion,
    user: User,
    reason: str | None = None,
    request_ctx: AuditRequestContext | None = None,
) -> CodeSuggestion:
    """Reject a ready/generating/stale code suggestion and record audit + timeline events."""
    if suggestion.status in (SuggestionStatus.REJECTED, SuggestionStatus.PR_CREATED):
        raise ConflictError(
            code="conflict",
            message=f"Cannot reject suggestion in status '{suggestion.status.value}'.",
        )

    suggestion.status = SuggestionStatus.REJECTED
    suggestion.rejected_by_user_id = user.id
    db.flush()

    db.add(
        IncidentEvent(
            incident_id=suggestion.incident_id,
            kind="suggestion_rejected",
            actor_user_id=user.id,
            data={
                "suggestion_id": str(suggestion.id),
                **({"reason": reason} if reason else {}),
            },
            created_at=utcnow(),
        )
    )
    audit_service.record(
        db,
        organization_id=suggestion.organization_id,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="code_suggestion.rejected",
        target_type="code_suggestion",
        target_id=str(suggestion.id),
        metadata={"incident_id": str(suggestion.incident_id)},
        request_ctx=request_ctx,
    )
    db.flush()
    return suggestion
