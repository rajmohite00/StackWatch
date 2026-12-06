"""Pydantic schemas for code suggestions, diff hunks, and API responses."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.modules.ai.enums import Confidence
from app.modules.suggestions.enums import (
    PrChecksStatus,
    PullRequestStatus,
    RiskLevel,
    SuggestionStatus,
    VerificationStatus,
)


class DiffLine(BaseModel):
    """Single line inside a unified diff hunk."""

    type: Literal["context", "add", "del"]
    old_no: int | None = None
    new_no: int | None = None
    text: str


class DiffHunk(BaseModel):
    """Parsed unified diff hunk with 1-based line ranges."""

    old_start: int
    old_lines: int
    new_start: int
    new_lines: int
    lines: list[DiffLine]


class SuggestionFileDiff(BaseModel):
    """Per-file diff metadata, blob SHA, line counts, and parsed hunks."""

    path: str
    original_content_sha: str
    additions: int
    deletions: int
    hunks: list[DiffHunk]


class SuggestionRepositoryRef(BaseModel):
    """Summary of the repository targeted by a code suggestion."""

    id: UUID
    full_name: str
    default_branch: str
    html_url: str


class CodeSuggestionCreateRequest(BaseModel):
    """Request body for POST /analyses/{analysis_id}/code-suggestions."""

    hypothesis_index: int = Field(ge=0, le=10)


class CodeSuggestionRejectRequest(BaseModel):
    """Request body for POST /code-suggestions/{suggestion_id}/reject."""

    reason: str | None = Field(default=None, max_length=500)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class CodeSuggestionSummaryRead(BaseModel):
    """Compact code suggestion summary listed on an incident detail view."""

    id: UUID
    incident_id: UUID
    analysis_id: UUID
    hypothesis_index: int
    status: SuggestionStatus
    risk: RiskLevel | None = None
    confidence: Confidence | None = None
    failure_reason: str | None = None
    created_at: datetime


class PullRequestCreateRequest(BaseModel):
    """Payload for POST /code-suggestions/{suggestion_id}/pull-request."""

    diff_sha256: str = Field(min_length=64, max_length=64)
    confirm_repository_full_name: str = Field(min_length=1, max_length=200)
    title: str | None = Field(default=None, max_length=200)
    draft: bool = True

    @field_validator("title")
    @classmethod
    def clean_title(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class PullRequestProposalRead(BaseModel):
    """Public representation of a PullRequestProposal and its verification state."""

    id: UUID
    code_suggestion_id: UUID
    status: PullRequestStatus
    branch_name: str
    github_pr_number: int | None = None
    github_pr_url: str | None = None
    head_sha: str | None = None
    approved_by_user_id: UUID | None = None
    approved_by_name: str | None = None
    approved_at: datetime
    approved_diff_sha256: str
    checks_status: PrChecksStatus
    merge_commit_sha: str | None = None
    verification_status: VerificationStatus
    verification_deployment_id: UUID | None = None
    verification_window_ends_at: datetime | None = None
    verification_details: dict[str, Any] = Field(default_factory=dict)
    error_code: str | None = None
    created_at: datetime


class CodeSuggestionRead(BaseModel):
    """Full code suggestion payload with structured hunks and unified diff."""

    id: UUID
    incident_id: UUID
    analysis_id: UUID
    repository: SuggestionRepositoryRef
    hypothesis_index: int
    status: SuggestionStatus
    base_sha: str
    files: list[SuggestionFileDiff] = Field(default_factory=list)
    unified_diff: str | None = None
    diff_sha256: str | None = None
    rationale: str | None = None
    risk: RiskLevel | None = None
    confidence: Confidence | None = None
    test_suggestions: list[str] = Field(default_factory=list)
    failure_reason: str | None = None
    created_at: datetime
