"""Pydantic schemas for code suggestions, diff hunks, and API responses."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.modules.ai.enums import Confidence
from app.modules.suggestions.enums import RiskLevel, SuggestionStatus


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
