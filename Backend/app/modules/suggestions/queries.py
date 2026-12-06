"""Database queries for code suggestions and tenant ownership."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.organizations.models import Membership, Organization
from app.modules.suggestions.enums import PullRequestStatus, VerificationStatus
from app.modules.suggestions.models import CodeSuggestion, PullRequestProposal


def get_suggestion_for_user(
    db: Session,
    *,
    suggestion_id: UUID,
    user_id: UUID,
) -> tuple[CodeSuggestion, Organization, Membership] | None:
    """Return (suggestion, organization, membership) if user belongs to the owning org."""
    row = db.execute(
        select(CodeSuggestion, Organization, Membership)
        .join(Organization, Organization.id == CodeSuggestion.organization_id)
        .join(
            Membership,
            (Membership.organization_id == Organization.id) & (Membership.user_id == user_id),
        )
        .where(CodeSuggestion.id == suggestion_id, Organization.deleted_at.is_(None))
    ).first()
    if row is None:
        return None
    return row[0], row[1], row[2]


def list_incident_suggestions(
    db: Session,
    *,
    incident_id: UUID,
    limit: int = 25,
) -> list[CodeSuggestion]:
    """Return code suggestions for an incident ordered newest-first."""
    return list(
        db.scalars(
            select(CodeSuggestion)
            .where(CodeSuggestion.incident_id == incident_id)
            .order_by(CodeSuggestion.created_at.desc(), CodeSuggestion.id.desc())
            .limit(limit)
        ).all()
    )


def count_org_suggestions_since(
    db: Session,
    *,
    organization_id: UUID,
    since: datetime,
) -> int:
    """Count code suggestions created for an organization since the given UTC timestamp."""
    count = db.scalar(
        select(func.count(CodeSuggestion.id)).where(
            CodeSuggestion.organization_id == organization_id,
            CodeSuggestion.created_at >= since,
        )
    )
    return int(count or 0)


def get_pr_proposal_by_suggestion_id(
    db: Session,
    *,
    suggestion_id: UUID,
) -> PullRequestProposal | None:
    """Return PullRequestProposal for a suggestion, if one exists."""
    return db.scalar(
        select(PullRequestProposal).where(PullRequestProposal.code_suggestion_id == suggestion_id)
    )


def list_pr_proposals_for_repo_pr(
    db: Session,
    *,
    repository_id: UUID,
    github_pr_number: int,
) -> list[PullRequestProposal]:
    """Find PullRequestProposals matching a GitHub PR number in a repository."""
    return list(
        db.scalars(
            select(PullRequestProposal)
            .join(CodeSuggestion, CodeSuggestion.id == PullRequestProposal.code_suggestion_id)
            .where(
                CodeSuggestion.repository_id == repository_id,
                PullRequestProposal.github_pr_number == github_pr_number,
            )
        ).all()
    )


def list_pr_proposals_by_head_sha(
    db: Session,
    *,
    repository_id: UUID,
    head_sha: str,
) -> list[PullRequestProposal]:
    """Find PullRequestProposals whose PR head SHA matches a GitHub check/status event."""
    return list(
        db.scalars(
            select(PullRequestProposal)
            .join(CodeSuggestion, CodeSuggestion.id == PullRequestProposal.code_suggestion_id)
            .where(
                CodeSuggestion.repository_id == repository_id,
                PullRequestProposal.head_sha == head_sha,
            )
        ).all()
    )


def list_merged_proposals_awaiting_deployment(
    db: Session,
    *,
    project_id: UUID,
) -> list[PullRequestProposal]:
    """Return merged proposals in a project not yet matched to a verification deployment."""
    return list(
        db.scalars(
            select(PullRequestProposal)
            .join(CodeSuggestion, CodeSuggestion.id == PullRequestProposal.code_suggestion_id)
            .join(Organization, Organization.id == PullRequestProposal.organization_id)
            .where(
                PullRequestProposal.status == PullRequestStatus.MERGED,
                PullRequestProposal.verification_status == VerificationStatus.PENDING,
                PullRequestProposal.verification_deployment_id.is_(None),
                PullRequestProposal.merge_commit_sha.is_not(None),
                Organization.deleted_at.is_(None),
                CodeSuggestion.repository_id.is_not(None),
            )
            .order_by(PullRequestProposal.approved_at.asc())
        ).all()
    )


def list_due_verifications(db: Session, *, now: datetime) -> list[PullRequestProposal]:
    """Return merged proposals whose 60-minute post-deploy verification window has ended."""
    return list(
        db.scalars(
            select(PullRequestProposal)
            .where(
                PullRequestProposal.status == PullRequestStatus.MERGED,
                PullRequestProposal.verification_status == VerificationStatus.PENDING,
                PullRequestProposal.verification_deployment_id.is_not(None),
                PullRequestProposal.verification_window_ends_at <= now,
            )
            .order_by(PullRequestProposal.verification_window_ends_at.asc())
            .limit(100)
        ).all()
    )


def list_stale_unmatched_merged_proposals(
    db: Session, *, cutoff: datetime
) -> list[PullRequestProposal]:
    """Return merged proposals >7 days old with no deployment matching the merge commit."""
    return list(
        db.scalars(
            select(PullRequestProposal)
            .where(
                PullRequestProposal.status == PullRequestStatus.MERGED,
                PullRequestProposal.verification_status == VerificationStatus.PENDING,
                PullRequestProposal.verification_deployment_id.is_(None),
                PullRequestProposal.updated_at <= cutoff,
            )
            .limit(100)
        ).all()
    )
