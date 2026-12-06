"""Deterministic fake LLM provider for tests, E2E, and local development."""

from __future__ import annotations

import json
import re
from typing import TypeVar

from pydantic import BaseModel

from app.modules.ai.enums import Confidence
from app.modules.ai.providers.base import LLMResult, Message
from app.modules.ai.schemas import (
    CodeSuggestionOutput,
    DeploymentCorrelation,
    FileChange,
    Hypothesis,
    RecommendedAction,
    RootCauseAnalysis,
)

T = TypeVar("T", bound=BaseModel)

_EVIDENCE_HEADER_RE = re.compile(r'<evidence\s+id="(ev_\d+)"\s+kind="([^"]+)"')
_FILE_BLOCK_RE = re.compile(r'<file\s+path="([^"]+)">\n([\s\S]*?)\n</file>')


def _extract_evidence_map(prompt_text: str) -> dict[str, str]:
    """Return mapping of kind -> first matching ev_X ID extracted from delimited tags."""
    by_kind: dict[str, str] = {}
    for ev_id, kind in _EVIDENCE_HEADER_RE.findall(prompt_text):
        by_kind.setdefault(kind, ev_id)
    return by_kind


def _generate_fake_code_suggestion(prompt_text: str) -> CodeSuggestionOutput:
    match = _FILE_BLOCK_RE.search(prompt_text)
    if match is None:
        raise ValueError(
            "FakeLLMProvider requires at least one <file> block for CodeSuggestionOutput."
        )
    file_path = match.group(1)
    raw_numbered_lines = match.group(2).splitlines()
    raw_lines = [line.split(": ", 1)[1] if ": " in line else line for line in raw_numbered_lines]
    target_line = next((ln for ln in raw_lines if ln.strip()), raw_lines[0] if raw_lines else "")
    suggested_line = (
        target_line.replace("200", "2000")
        if "200" in target_line
        else (f"{target_line}  # guarded" if target_line else "# suggested fix")
    )
    return CodeSuggestionOutput(
        summary=f"Adjust timeout or guard in {file_path}",
        rationale=(
            f"Candidate file {file_path} aligns with the selected incident hypothesis. "
            "Adjusting the failing threshold may mitigate the observed errors."
        ),
        changes=[
            FileChange(
                path=file_path,
                original_snippet=target_line or "# placeholder",
                suggested_snippet=suggested_line,
                explanation="Targeted update based on incident telemetry and source snippet.",
            )
        ],
        risk="low",
        confidence=Confidence.MEDIUM,
        test_suggestions=[
            f"Add regression test covering {file_path} behavior under high latency.",
        ],
    )


class FakeLLMProvider:
    """Deterministic fixture-based provider selecting causes by incident evidence."""

    name = "fake"

    def __init__(self, *, model_name: str = "stackwatch-fake-v1") -> None:
        self.model_name = model_name

    def generate_structured(
        self,
        *,
        system: str,
        messages: list[Message],
        schema: type[T],
        max_output_tokens: int,
        timeout_s: float,
    ) -> LLMResult[T]:
        _ = (system, max_output_tokens, timeout_s)
        combined = "\n".join(m.content for m in messages)
        if schema.__name__ == "CodeSuggestionOutput":
            suggestion_out = _generate_fake_code_suggestion(combined)
            raw_text = suggestion_out.model_dump_json()
            parsed = schema.model_validate(json.loads(raw_text))
            return LLMResult(
                parsed=parsed,
                raw_text=raw_text,
                input_tokens=max(120, int(len(combined) / 3.5)),
                output_tokens=max(80, int(len(raw_text) / 3.5)),
            )

        by_kind = _extract_evidence_map(combined)

        incident_ev = by_kind.get("incident", "ev_1")
        checks_ev = by_kind.get("check_summary")
        failure_ev = by_kind.get("failure_samples")
        timing_ev = by_kind.get("timing_breakdown")
        baseline_ev = by_kind.get("baseline")
        deployment_ev = by_kind.get("deployment")
        comparison_ev = by_kind.get("comparison")
        ssl_ev = by_kind.get("ssl")
        other_ev = by_kind.get("other_monitors")

        hypotheses: list[Hypothesis] = []
        actions: list[RecommendedAction] = []
        missing: list[str] = []

        if ssl_ev is not None:
            summary = (
                "TLS certificate validation or expiration issue detected for the monitored "
                "HTTPS endpoint."
            )
            impact = "HTTPS clients may reject connections or receive certificate warnings."
            hypotheses.append(
                Hypothesis(
                    title="Certificate expiration or chain validation mismatch",
                    explanation=(
                        "TLS inspection recorded an expiring or invalid certificate. "
                        "This is consistent with an unrenewed ACME certificate or "
                        "incomplete intermediate chain."
                    ),
                    confidence=Confidence.MEDIUM,
                    evidence_ids=[ev for ev in (ssl_ev, incident_ev) if ev],
                    suggested_checks=[
                        "Inspect active certificate dates and chain with openssl s_client.",
                        "Verify automated certificate renewal jobs on the ingress/proxy.",
                    ],
                    relates_to_code=False,
                )
            )
            actions.append(
                RecommendedAction(
                    title="Renew and verify TLS certificate chain",
                    description=(
                        "Check ACME/DNS validation logs and deploy an updated valid certificate."
                    ),
                    priority="now",
                    evidence_ids=[ssl_ev],
                )
            )
        elif comparison_ev is not None:
            summary = (
                "Endpoint latency or error rate regressed compared to the pre-deployment baseline."
            )
            impact = "Users experienced elevated response latency or failed requests after rollout."
            cites = [ev for ev in (comparison_ev, deployment_ev, baseline_ev, incident_ev) if ev]
            hypotheses.append(
                Hypothesis(
                    title="Post-deployment performance or error regression",
                    explanation=(
                        "Comparison metrics show degraded latency or elevated failures after the "
                        "deployment window. Correlation in time with the deployment is consistent "
                        "with a recent code or config regression, though not proof on its own."
                    ),
                    confidence=Confidence.HIGH if len(cites) >= 2 else Confidence.MEDIUM,
                    evidence_ids=cites,
                    suggested_checks=[
                        "Inspect database query latencies or upstream calls changed in deploy.",
                        "Compare application error logs before and after deployment completion.",
                    ],
                    relates_to_code=True,
                )
            )
            if timing_ev:
                hypotheses.append(
                    Hypothesis(
                        title="Increased upstream application TTFB during incident",
                        explanation=(
                            "Timing breakdown may indicate higher TTFB relative to "
                            "DNS/connect/TLS phases, pointing toward application or downstream "
                            "dependency slowness."
                        ),
                        confidence=Confidence.MEDIUM,
                        evidence_ids=[timing_ev, incident_ev],
                        suggested_checks=[
                            "Profile slow endpoints and database queries during the window."
                        ],
                        relates_to_code=False,
                    )
                )
            actions.append(
                RecommendedAction(
                    title="Inspect correlated deployment changes",
                    description=(
                        "Review commits and runtime configuration changes in the correlated "
                        "deployment."
                    ),
                    priority="now",
                    evidence_ids=[ev for ev in (comparison_ev, deployment_ev) if ev],
                )
            )
        else:
            summary = (
                "Monitored endpoint failed consecutive health checks during the incident window."
            )
            impact = "Service availability dropped for requests reaching the monitored target."
            cites = [ev for ev in (failure_ev, checks_ev, incident_ev) if ev]
            has_strong = failure_ev is not None and len({incident_ev, *(cites)}) >= 2
            hypotheses.append(
                Hypothesis(
                    title="Upstream endpoint error or availability failure",
                    explanation=(
                        "Consecutive monitor checks returned failing HTTP statuses or connection "
                        "errors. Available evidence is consistent with an application crash, "
                        "dependency outage, or bad rollout."
                    ),
                    confidence=Confidence.HIGH if has_strong else Confidence.MEDIUM,
                    evidence_ids=cites or [incident_ev],
                    suggested_checks=[
                        "Check application logs and reverse-proxy status around incident start.",
                        "Verify downstream database and Redis connectivity from the service.",
                    ],
                    relates_to_code=deployment_ev is not None,
                )
            )
            if other_ev:
                hypotheses.append(
                    Hypothesis(
                        title="Isolated vs shared service scope check",
                        explanation=(
                            "Sibling monitor statuses help distinguish between an isolated "
                            "endpoint issue and a project-wide outage."
                        ),
                        confidence=Confidence.LOW,
                        evidence_ids=[other_ev, incident_ev],
                        suggested_checks=[
                            "Confirm whether unaffected monitors share the same host."
                        ],
                        relates_to_code=False,
                    )
                )
            actions.append(
                RecommendedAction(
                    title="Inspect failing response samples and service logs",
                    description=(
                        "Review recent error responses and host process health to confirm the "
                        "failing component."
                    ),
                    priority="now",
                    evidence_ids=[failure_ev or checks_ev or incident_ev],
                )
            )

        if deployment_ev is not None:
            dep_corr = DeploymentCorrelation(
                deployment_evidence_id=deployment_ev,
                assessment="possibly_related" if comparison_ev is None else "likely_related",
                reasoning=(
                    "Incident opened shortly after the recorded deployment. Timing correlation "
                    "alone does not prove causation without code and log verification."
                ),
            )
        else:
            dep_corr = DeploymentCorrelation(
                deployment_evidence_id=None,
                assessment="unknown",
                reasoning="No recent deployment was correlated with this incident.",
            )

        if deployment_ev is not None:
            missing.append(
                "Source code diff and server application logs were not included in this analysis."
            )
        else:
            missing.append("Application server logs and trace metrics were not available.")

        rca = RootCauseAnalysis(
            summary=summary,
            impact=impact,
            hypotheses=hypotheses,
            recommended_actions=actions,
            deployment_correlation=dep_corr,
            missing_evidence=missing,
            needs_source_code=deployment_ev is not None,
        )

        raw_text = rca.model_dump_json()
        parsed = schema.model_validate(json.loads(raw_text))
        return LLMResult(
            parsed=parsed,
            raw_text=raw_text,
            input_tokens=max(100, int(len(combined) / 3.5)),
            output_tokens=max(80, int(len(raw_text) / 3.5)),
        )
