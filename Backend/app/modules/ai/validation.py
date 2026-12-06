"""Server-side validation, confidence calibration, language checks, and sanitization."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

from app.modules.ai.enums import Confidence
from app.modules.ai.schemas import (
    DeploymentCorrelation,
    EvidenceBundle,
    EvidenceItem,
    Hypothesis,
    RecommendedAction,
    RootCauseAnalysis,
)

_HIGH_CONFIDENCE_KINDS = frozenset({"comparison", "failure_samples", "diff_patch", "source_file"})

_OVERCONFIDENT_RE = re.compile(
    r"(?:\bthe root cause is\b|\bdefinitely\b|\bcertainly\b|100%)",
    re.IGNORECASE,
)

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_UNSAFE_MD_LINK_RE = re.compile(r"!?\[([^\]]*)\]\(([^)]*)\)")


@dataclass(frozen=True, slots=True)
class ValidationOutcome:
    """Outcome of post-LLM validation rules from 11-AI-ENGINE §5.1."""

    analysis: RootCauseAnalysis | None
    warnings: list[str]
    error_code: str | None = None


def sanitize_safe_text(text: str) -> str:
    """Strip HTML tags and unsafe markdown links while keeping plain text and inline code."""
    if not text:
        return text
    # Convert markdown links/images [label](url) to plain "label" so unsafe URIs cannot pass.
    cleaned = _UNSAFE_MD_LINK_RE.sub(lambda m: m.group(1) or m.group(2), text)
    # Remove any raw HTML tags and decode standard entities cleanly.
    cleaned = _HTML_TAG_RE.sub("", cleaned)
    return html.unescape(cleaned).strip()


def _has_overconfident_language(analysis: RootCauseAnalysis) -> bool:
    if _OVERCONFIDENT_RE.search(analysis.summary):
        return True
    return any(_OVERCONFIDENT_RE.search(h.explanation) for h in analysis.hypotheses)


def _add_warning(warnings: list[str], code: str) -> None:
    if code not in warnings:
        warnings.append(code)


def validate_and_sanitize_analysis(
    raw_analysis: RootCauseAnalysis,
    bundle: EvidenceBundle,
) -> ValidationOutcome:
    """Apply citation filtering, confidence downgrades, correlation guards, and sanitization."""
    evidence_by_id: dict[str, EvidenceItem] = {item.id: item for item in bundle.items}
    valid_ids = set(evidence_by_id.keys())
    has_deployment_evidence = any(item.kind == "deployment" for item in bundle.items)
    warnings: list[str] = []

    kept_hypotheses: list[Hypothesis] = []
    for hyp in raw_analysis.hypotheses:
        if not hyp.evidence_ids or any(eid not in valid_ids for eid in hyp.evidence_ids):
            _add_warning(warnings, "unknown_evidence_dropped")
            continue

        calibrated_confidence = hyp.confidence
        if hyp.confidence == Confidence.HIGH:
            cited_items = [evidence_by_id[eid] for eid in hyp.evidence_ids]
            distinct_kinds = {item.kind for item in cited_items}
            has_strong_kind = any(item.kind in _HIGH_CONFIDENCE_KINDS for item in cited_items)
            if len(distinct_kinds) < 2 or not has_strong_kind:
                calibrated_confidence = Confidence.MEDIUM
                _add_warning(warnings, "confidence_downgraded")

        kept_hypotheses.append(
            Hypothesis(
                title=sanitize_safe_text(hyp.title)[:140] or "Possible cause",
                explanation=sanitize_safe_text(hyp.explanation)[:1500] or "See cited evidence.",
                confidence=calibrated_confidence,
                evidence_ids=list(dict.fromkeys(hyp.evidence_ids)),
                suggested_checks=[
                    sanitize_safe_text(c) for c in hyp.suggested_checks if sanitize_safe_text(c)
                ][:5],
                relates_to_code=hyp.relates_to_code,
            )
        )

    if not kept_hypotheses:
        return ValidationOutcome(
            analysis=None,
            warnings=warnings,
            error_code="no_supported_hypotheses",
        )

    kept_actions: list[RecommendedAction] = []
    for act in raw_analysis.recommended_actions:
        if not act.evidence_ids or any(eid not in valid_ids for eid in act.evidence_ids):
            _add_warning(warnings, "unknown_evidence_dropped")
            continue
        kept_actions.append(
            RecommendedAction(
                title=sanitize_safe_text(act.title)[:140] or "Verify state",
                description=sanitize_safe_text(act.description)[:800] or "Check cited evidence.",
                priority=act.priority,
                evidence_ids=list(dict.fromkeys(act.evidence_ids)),
            )
        )

    corr = raw_analysis.deployment_correlation
    dep_ev_id = corr.deployment_evidence_id
    if not has_deployment_evidence:
        corr = DeploymentCorrelation(
            deployment_evidence_id=None,
            assessment="unknown",
            reasoning=sanitize_safe_text(corr.reasoning)[:600]
            or "No correlated deployment evidence was available for this incident.",
        )
    else:
        if dep_ev_id is not None and (
            dep_ev_id not in evidence_by_id or evidence_by_id[dep_ev_id].kind != "deployment"
        ):
            dep_ev_id = next(
                (item.id for item in bundle.items if item.kind == "deployment"),
                None,
            )
        corr = DeploymentCorrelation(
            deployment_evidence_id=dep_ev_id,
            assessment=corr.assessment,
            reasoning=sanitize_safe_text(corr.reasoning)[:600]
            or "Deployment timing correlation requires manual verification.",
        )

    sanitized = RootCauseAnalysis(
        summary=sanitize_safe_text(raw_analysis.summary)[:600] or "Incident analysis completed.",
        impact=sanitize_safe_text(raw_analysis.impact)[:400] or "Service reliability affected.",
        hypotheses=kept_hypotheses[:5],
        recommended_actions=kept_actions[:6],
        deployment_correlation=corr,
        missing_evidence=[
            sanitize_safe_text(item)
            for item in raw_analysis.missing_evidence
            if sanitize_safe_text(item)
        ][:6],
        needs_source_code=raw_analysis.needs_source_code,
    )

    if _has_overconfident_language(sanitized):
        _add_warning(warnings, "overconfident_language")

    return ValidationOutcome(analysis=sanitized, warnings=warnings, error_code=None)
