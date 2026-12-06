"""Pydantic schemas for AI evidence, structured RCA responses, API reads, and feedback."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.modules.ai.enums import AnalysisTrigger, Confidence, FeedbackRating, JobStatus


class EvidenceItem(BaseModel):
    """Single piece of redacted incident evidence passed to the LLM."""

    id: str = Field(pattern=r"^ev_\d+$")
    kind: str
    title: str
    data: dict[str, Any]
    source_ref: str | None = None


class EvidenceBundle(BaseModel):
    """Complete ordered evidence bundle plus omitted-evidence hints."""

    items: list[EvidenceItem]
    missing_evidence_hints: list[str] = Field(default_factory=list)
    estimated_tokens: int = 0


class Hypothesis(BaseModel):
    """One calibrated possible cause grounded in cited evidence IDs."""

    title: str = Field(min_length=1, max_length=140)
    explanation: str = Field(min_length=1, max_length=1500)
    confidence: Confidence
    evidence_ids: list[str] = Field(min_length=1, max_length=10)
    suggested_checks: list[str] = Field(default_factory=list, max_length=5)
    relates_to_code: bool = False


class RecommendedAction(BaseModel):
    """One prioritized follow-up action grounded in cited evidence IDs."""

    title: str = Field(min_length=1, max_length=140)
    description: str = Field(min_length=1, max_length=800)
    priority: Literal["now", "soon", "later"]
    evidence_ids: list[str] = Field(min_length=1, max_length=10)


class DeploymentCorrelation(BaseModel):
    """Calibrated assessment of whether a deployment is linked to the incident."""

    deployment_evidence_id: str | None = None
    assessment: Literal["likely_related", "possibly_related", "unlikely_related", "unknown"]
    reasoning: str = Field(min_length=1, max_length=600)


class RootCauseAnalysis(BaseModel):
    """Strict structured output returned by the LLM for root cause analysis."""

    summary: str = Field(min_length=1, max_length=600)
    impact: str = Field(min_length=1, max_length=400)
    hypotheses: list[Hypothesis] = Field(min_length=1, max_length=5)
    recommended_actions: list[RecommendedAction] = Field(default_factory=list, max_length=6)
    deployment_correlation: DeploymentCorrelation
    missing_evidence: list[str] = Field(default_factory=list, max_length=6)
    needs_source_code: bool = False


class FileChange(BaseModel):
    """Exact snippet-based replacement proposed by the AI code suggestion engine."""

    path: str
    original_snippet: str = Field(min_length=1, max_length=8000)
    suggested_snippet: str = Field(max_length=8000)
    explanation: str = Field(min_length=1, max_length=600)


class CodeSuggestionOutput(BaseModel):
    """Strict structured output returned by the LLM for fix-1.0 code suggestions."""

    summary: str = Field(min_length=1, max_length=200)
    rationale: str = Field(min_length=1, max_length=2000)
    changes: list[FileChange] = Field(min_length=1, max_length=5)
    risk: Literal["low", "medium", "high"]
    confidence: Confidence
    test_suggestions: list[str] = Field(default_factory=list, max_length=6)


class AnalysisCreateRequest(BaseModel):
    """Request body for triggering a manual AI analysis."""

    use_source_code: bool = False


class AnalysisFeedbackCreate(BaseModel):
    """Request body for submitting or updating feedback on an AI analysis."""

    rating: FeedbackRating
    comment: str | None = Field(default=None, max_length=1000)

    @field_validator("comment")
    @classmethod
    def clean_comment(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class AnalysisFeedbackRead(BaseModel):
    """Feedback summary attached to an analysis read."""

    id: UUID
    rating: FeedbackRating
    comment: str | None = None
    created_at: datetime


class AnalysisRead(BaseModel):
    """API representation of an AI incident analysis."""

    id: UUID
    incident_id: UUID
    status: JobStatus
    trigger: AnalysisTrigger
    used_source_code: bool
    provider: str | None = None
    model: str | None = None
    prompt_version: str
    result: RootCauseAnalysis | None = None
    evidence: list[EvidenceItem] = Field(default_factory=list)
    validation_warnings: list[str] = Field(default_factory=list)
    error_code: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    created_at: datetime
    completed_at: datetime | None = None
    my_feedback: AnalysisFeedbackRead | None = None


class IncidentReportImpact(BaseModel):
    """Measured uptime and error metrics during the incident window."""

    ai_impact_summary: str
    total_checks: int
    failed_checks: int
    uptime_pct: float | None = None
    error_rate: float | None = None


class IncidentReportTimelineEntry(BaseModel):
    """Deterministic timeline entry rendered into incident reports."""

    timestamp: datetime
    kind: str
    actor_name: str | None = None
    summary: str


class IncidentReportJson(BaseModel):
    """Deterministic structured incident report derived from DB state and latest AI analysis."""

    incident_id: UUID
    title: str
    project_name: str
    monitor_name: str | None = None
    severity: str
    status: str
    opened_at: datetime
    acknowledged_at: datetime | None = None
    resolved_at: datetime | None = None
    duration_seconds: int
    analysis_id: UUID
    ai_summary: str
    impact: IncidentReportImpact
    timeline: list[IncidentReportTimelineEntry]
    possible_causes: list[Hypothesis]
    deployment_correlation: DeploymentCorrelation
    actions_taken: list[IncidentReportTimelineEntry]
    recommended_follow_ups: list[RecommendedAction]
    missing_evidence: list[str]
    evidence: list[EvidenceItem]
    generated_at: datetime
    disclaimer: str
