"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  Code2,
  GitCommitHorizontal,
  Loader2,
  RefreshCw,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react";
import { toast } from "sonner";
import { ErrorState } from "@/components/feedback/error-state";
import { RelativeTime } from "@/components/feedback/relative-time";
import { EvidenceList } from "@/components/incidents/evidence-list";
import { SafeMarkdown } from "@/components/incidents/safe-markdown";
import { ConfidenceBadge } from "@/components/status/confidence-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { ApiError } from "@/lib/api/errors";
import {
  aiKeys,
  incidentAnalysesQueryOptions,
  metaQueryOptions,
  submitAnalysisFeedback,
  triggerIncidentAnalysis,
  type AnalysisRead,
  type FeedbackRating,
} from "@/lib/api/queries/ai";
import { incidentKeys } from "@/lib/api/queries/incidents";
import { projectDetailQueryOptions } from "@/lib/api/queries/projects";
import { generateCodeSuggestion, suggestionKeys } from "@/lib/api/queries/suggestions";
import { cn } from "@/lib/utils";

const CORRELATION_LABELS: Record<
  string,
  { label: string; variant: "destructive" | "warning" | "secondary" }
> = {
  likely_related: { label: "Likely related", variant: "destructive" },
  possibly_related: { label: "Possibly related", variant: "warning" },
  unlikely_related: { label: "Unlikely related", variant: "secondary" },
  unknown: { label: "Unknown", variant: "secondary" },
};

const ERROR_DESCRIPTIONS: Record<string, string> = {
  provider_timeout: "Analysis failed: the AI provider did not respond in time.",
  invalid_output: "Analysis failed: the AI provider returned malformed structured output.",
  no_supported_hypotheses:
    "Analysis failed: no claims were supported by verifiable incident evidence.",
  ai_disabled: "AI analysis is disabled for this project or instance.",
  provider_not_configured: "AI provider credentials are not configured.",
  provider_error: "The AI provider rejected the request.",
};

export type AnalysisPanelProps = {
  orgSlug: string;
  projectId: string;
  incidentId: string;
  canRunAi: boolean;
  canGenerateSuggestions?: boolean;
};

export function AnalysisPanel({
  orgSlug,
  projectId,
  incidentId,
  canRunAi,
  canGenerateSuggestions = false,
}: AnalysisPanelProps) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const metaQuery = useQuery(metaQueryOptions());
  const projectQuery = useQuery(projectDetailQueryOptions(projectId));
  const analysesQuery = useQuery(incidentAnalysesQueryOptions(incidentId));

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [highlightedEvidence, setHighlightedEvidence] = useState<string | null>(null);
  const [triggering, setTriggering] = useState(false);
  const [generatingHypothesisIdx, setGeneratingHypothesisIdx] = useState<number | null>(null);
  const [limitErrorMessage, setLimitErrorMessage] = useState<string | null>(null);

  const [feedbackComment, setFeedbackComment] = useState("");
  const [savingFeedback, setSavingFeedback] = useState(false);

  const meta = metaQuery.data;
  const project = projectQuery.data;
  const hasCodeAccess = Boolean(project?.code_access);
  const analyses = analysesQuery.data ?? [];
  const activeAnalysis: AnalysisRead | undefined =
    analyses.find((a) => a.id === selectedId) ?? analyses[0];

  async function handleRunAnalysis(useSourceCode = false) {
    setTriggering(true);
    setLimitErrorMessage(null);
    try {
      const created = await triggerIncidentAnalysis(incidentId, {
        use_source_code: useSourceCode,
      });
      setSelectedId(created.id);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: aiKeys.incidentAnalyses(incidentId) }),
        queryClient.invalidateQueries({ queryKey: incidentKeys.detail(incidentId) }),
      ]);
      toast.success(
        useSourceCode ? "Source-aware AI analysis queued." : "AI analysis queued."
      );
    } catch (err) {
      if (err instanceof ApiError && err.code === "daily_limit_reached") {
        setLimitErrorMessage(err.message);
        toast.error(err.message);
      } else {
        toast.error(err instanceof ApiError ? err.message : "Failed to start AI analysis.");
      }
    } finally {
      setTriggering(false);
    }
  }

  async function handleGenerateSuggestion(hypothesisIndex: number) {
    if (!activeAnalysis) return;
    setGeneratingHypothesisIdx(hypothesisIndex);
    try {
      const created = await generateCodeSuggestion(activeAnalysis.id, hypothesisIndex);
      await queryClient.invalidateQueries({
        queryKey: suggestionKeys.incidentList(incidentId),
      });
      toast.success("Code suggestion queued.");
      router.push(`/o/${orgSlug}/suggestions/${created.id}`);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to generate code suggestion.");
    } finally {
      setGeneratingHypothesisIdx(null);
    }
  }

  async function handleFeedback(rating: FeedbackRating) {
    if (!activeAnalysis) return;
    setSavingFeedback(true);
    try {
      await submitAnalysisFeedback(activeAnalysis.id, {
        rating,
        comment: feedbackComment.trim() || null,
      });
      await queryClient.invalidateQueries({ queryKey: aiKeys.incidentAnalyses(incidentId) });
      toast.success("Feedback recorded.");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to save feedback.");
    } finally {
      setSavingFeedback(false);
    }
  }

  function handleJumpToEvidence(evidenceId: string) {
    setHighlightedEvidence(evidenceId);
    const el = document.getElementById(`evidence-${evidenceId}`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }

  if (analysesQuery.isLoading || metaQuery.isLoading || projectQuery.isLoading) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>AI analysis</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <Skeleton className="h-6 w-44" />
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-36 w-full" />
        </CardContent>
      </Card>
    );
  }

  if (analysesQuery.error) {
    return (
      <ErrorState
        error={analysesQuery.error}
        onRetry={() => void analysesQuery.refetch()}
      />
    );
  }

  const aiConfigured = meta ? meta.features.ai : true;
  const projectAiEnabled = project ? project.ai_enabled : true;

  if (!aiConfigured) {
    return (
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Sparkles className="h-4 w-4 text-muted" />
            <span>AI analysis</span>
          </CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-muted">
            AI analysis is not configured for this StackWatch instance.
          </p>
        </CardContent>
      </Card>
    );
  }

  if (!projectAiEnabled && !activeAnalysis) {
    return (
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Sparkles className="h-4 w-4 text-muted" />
            <span>AI analysis</span>
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <p className="text-sm text-muted">
            AI analysis is turned off for this project.
          </p>
          <Button asChild variant="outline" size="sm">
            <Link href={`/o/${orgSlug}/projects/${projectId}/settings`}>
              Project settings
            </Link>
          </Button>
        </CardContent>
      </Card>
    );
  }

  const isRunning =
    activeAnalysis?.status === "queued" || activeAnalysis?.status === "running";
  const result = activeAnalysis?.result ?? null;
  const warnings = activeAnalysis?.validation_warnings ?? [];
  const overconfident = warnings.includes("overconfident_language");

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <CardTitle className="flex items-center gap-2 text-base">
            <Sparkles className="h-4 w-4 text-accent" />
            <span>AI analysis</span>
          </CardTitle>
          {activeAnalysis && (
            <p className="text-xs text-muted">
              {activeAnalysis.model ?? activeAnalysis.provider ?? "fake"} ·{" "}
              {activeAnalysis.prompt_version} ·{" "}
              <RelativeTime value={activeAnalysis.created_at} />
            </p>
          )}
        </div>

        <div className="flex items-center gap-2">
          {analyses.length > 1 && (
            <select
              id="analysis-history-select"
              name="analysis_history"
              aria-label="Analysis history"
              value={activeAnalysis?.id ?? ""}
              onChange={(e) => setSelectedId(e.target.value)}
              className="h-8 rounded-md border border-border bg-background px-2 text-xs text-text"
            >
              {analyses.map((a, idx) => (
                <option key={a.id} value={a.id}>
                  {idx === 0 ? "Latest" : `Run #${analyses.length - idx}`} ({a.status})
                </option>
              ))}
            </select>
          )}

          {canRunAi && projectAiEnabled && (
            <div className="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={triggering || isRunning}
                onClick={() => void handleRunAnalysis(false)}
              >
                {triggering ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <RefreshCw className="h-3.5 w-3.5" />
                )}
                <span>{activeAnalysis ? "Re-run analysis" : "Run analysis"}</span>
              </Button>

              {hasCodeAccess && (
                <Button
                  type="button"
                  size="sm"
                  disabled={triggering || isRunning}
                  onClick={() => void handleRunAnalysis(true)}
                >
                  <Code2 className="h-3.5 w-3.5" />
                  <span>Re-run with source code</span>
                </Button>
              )}
            </div>
          )}
        </div>
      </CardHeader>

      <CardContent className="space-y-5">
        {limitErrorMessage && (
          <div
            role="alert"
            className="rounded-lg border border-status-degraded/40 bg-status-degraded/10 p-3 text-xs text-text"
          >
            {limitErrorMessage}
          </div>
        )}

        {!activeAnalysis && (
          <div className="space-y-2 rounded-lg border border-dashed border-border-strong bg-background p-4 text-sm text-muted">
            <p>No AI analysis has been run for this incident yet.</p>
            <p className="text-xs">
              StackWatch analyzes check history, failure samples, timing breakdowns, and recent
              deployments without touching your source code unless granted.
            </p>
          </div>
        )}

        {isRunning && (
          <div className="flex items-center gap-2.5 rounded-lg border border-border bg-background p-4 text-sm text-text">
            <Loader2 className="h-4 w-4 animate-spin text-accent" />
            <span>Collecting incident evidence and running analysis…</span>
          </div>
        )}

        {activeAnalysis?.status === "failed" && (
          <div className="space-y-3 rounded-lg border border-status-down/30 bg-status-down/5 p-4">
            <div className="flex items-start gap-2 text-sm font-medium text-status-down">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>
                {ERROR_DESCRIPTIONS[activeAnalysis.error_code ?? ""] ??
                  `Analysis failed (${activeAnalysis.error_code ?? "unknown_error"}).`}
              </span>
            </div>
            {canRunAi && projectAiEnabled && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={triggering}
                onClick={() => void handleRunAnalysis()}
              >
                Retry analysis
              </Button>
            )}
          </div>
        )}

        {activeAnalysis?.status === "completed" && result && (
          <>
            <div
              className={cn(
                "rounded-lg border px-3 py-2.5 text-xs",
                overconfident
                  ? "border-status-degraded/50 bg-status-degraded/10 text-text"
                  : "border-border bg-background text-muted"
              )}
            >
              <span className="font-medium text-text">AI-assisted analysis:</span> Possible causes
              are ranked from collected telemetry and may be incomplete or wrong. Verify evidence
              before acting.
            </div>

            {warnings.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {warnings.map((w) => (
                  <Badge key={w} variant="secondary" className="font-mono text-[11px]">
                    {w}
                  </Badge>
                ))}
              </div>
            )}

            <div className="space-y-1.5">
              <h3 className="text-xs font-medium uppercase tracking-wider text-muted">Summary</h3>
              <SafeMarkdown content={result.summary} />
            </div>

            <div className="space-y-1.5">
              <h3 className="text-xs font-medium uppercase tracking-wider text-muted">Impact</h3>
              <SafeMarkdown content={result.impact} className="text-sm text-muted" />
            </div>

            <div className="space-y-3">
              <h3 className="text-xs font-medium uppercase tracking-wider text-muted">
                Possible causes ({result.hypotheses.length})
              </h3>
              <div className="space-y-3">
                {result.hypotheses.map((hyp, index) => (
                  <div
                    key={`${hyp.title}-${index}`}
                    className="space-y-2 rounded-lg border border-border bg-background p-3.5"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <p className="text-sm font-medium text-text">
                        {index + 1}. {hyp.title}
                      </p>
                      <ConfidenceBadge confidence={hyp.confidence} />
                    </div>
                    <SafeMarkdown content={hyp.explanation} className="text-xs text-muted" />

                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-[11px] text-muted">Evidence:</span>
                      {hyp.evidence_ids.map((evId) => (
                        <button
                          key={evId}
                          type="button"
                          onClick={() => handleJumpToEvidence(evId)}
                          className="rounded border border-border bg-surface px-1.5 py-0.5 font-mono text-[11px] text-accent hover:border-accent"
                        >
                          {evId}
                        </button>
                      ))}
                    </div>

                    {(hyp.suggested_checks ?? []).length > 0 && (
                      <div className="border-t border-border pt-2">
                        <p className="mb-1 text-[11px] font-medium text-text">
                          Suggested verification checks:
                        </p>
                        <ul className="list-disc space-y-0.5 pl-4 text-xs text-muted">
                          {(hyp.suggested_checks ?? []).map((chk, chkIdx) => (
                            <li key={chkIdx}>{chk}</li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {canGenerateSuggestions &&
                      hasCodeAccess &&
                      meta?.features.code_suggestions !== false &&
                      (hyp.relates_to_code ||
                        hyp.evidence_ids.some((eid) => {
                          const ev = (activeAnalysis.evidence ?? []).find((e) => e.id === eid);
                          return ev?.kind === "diff_patch" || ev?.kind === "source_file";
                        })) && (
                        <div className="border-t border-border pt-2">
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            disabled={generatingHypothesisIdx !== null}
                            onClick={() => void handleGenerateSuggestion(index)}
                          >
                            {generatingHypothesisIdx === index ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            ) : (
                              <Code2 className="h-3.5 w-3.5" />
                            )}
                            <span>Generate code suggestion</span>
                          </Button>
                        </div>
                      )}
                  </div>
                ))}
              </div>
            </div>

            <div className="space-y-2 rounded-lg border border-border bg-background p-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 text-xs font-medium text-text">
                  <GitCommitHorizontal className="h-3.5 w-3.5 text-muted" />
                  <span>Deployment correlation</span>
                </span>
                <Badge
                  variant={
                    (
                      CORRELATION_LABELS[result.deployment_correlation.assessment] ??
                      CORRELATION_LABELS.unknown
                    ).variant
                  }
                >
                  {
                    (
                      CORRELATION_LABELS[result.deployment_correlation.assessment] ??
                      CORRELATION_LABELS.unknown
                    ).label
                  }
                </Badge>
              </div>
              <SafeMarkdown
                content={result.deployment_correlation.reasoning}
                className="text-xs text-muted"
              />
            </div>

            {(result.recommended_actions ?? []).length > 0 && (
              <div className="space-y-2">
                <h3 className="text-xs font-medium uppercase tracking-wider text-muted">
                  Recommended actions
                </h3>
                <ul className="space-y-2">
                  {(result.recommended_actions ?? []).map((act, idx) => (
                    <li
                      key={`${act.title}-${idx}`}
                      className="space-y-1 rounded-lg border border-border bg-background p-3 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-medium text-text">{act.title}</span>
                        <Badge variant="secondary" className="uppercase">
                          {act.priority}
                        </Badge>
                      </div>
                      <SafeMarkdown content={act.description} className="text-xs text-muted" />
                      <div className="flex flex-wrap gap-1 pt-0.5">
                        {act.evidence_ids.map((evId) => (
                          <button
                            key={evId}
                            type="button"
                            onClick={() => handleJumpToEvidence(evId)}
                            className="rounded border border-border bg-surface px-1.5 py-0.5 font-mono text-[11px] text-accent hover:border-accent"
                          >
                            {evId}
                          </button>
                        ))}
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {(result.missing_evidence ?? []).length > 0 && (
              <div className="space-y-1.5">
                <h3 className="text-xs font-medium uppercase tracking-wider text-muted">
                  Missing evidence
                </h3>
                <ul className="list-disc space-y-0.5 pl-4 text-xs text-muted">
                  {(result.missing_evidence ?? []).map((item, idx) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
              </div>
            )}

            <EvidenceList
              evidence={activeAnalysis.evidence ?? []}
              highlightedId={highlightedEvidence}
            />

            <div className="space-y-3 border-t border-border pt-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-medium text-text">Was this analysis helpful?</span>
                {activeAnalysis.my_feedback && (
                  <span className="inline-flex items-center gap-1 text-xs text-status-up">
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    <span>
                      Rated {activeAnalysis.my_feedback.rating.replace("_", " ")}
                    </span>
                  </span>
                )}
              </div>

              {canRunAi && (
                <>
                  <Textarea
                    id="analysis-feedback-comment"
                    name="feedback_comment"
                    aria-label="Feedback comment"
                    value={feedbackComment}
                    onChange={(e) => setFeedbackComment(e.target.value)}
                    placeholder="Optional note on accuracy or missing context…"
                    rows={2}
                    maxLength={1000}
                    className="text-xs"
                  />
                  <div className="flex items-center gap-2">
                    <Button
                      type="button"
                      size="sm"
                      variant={
                        activeAnalysis.my_feedback?.rating === "helpful" ? "default" : "outline"
                      }
                      disabled={savingFeedback}
                      onClick={() => void handleFeedback("helpful")}
                    >
                      <ThumbsUp className="h-3.5 w-3.5" />
                      <span>Helpful</span>
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant={
                        activeAnalysis.my_feedback?.rating === "not_helpful"
                          ? "destructive"
                          : "outline"
                      }
                      disabled={savingFeedback}
                      onClick={() => void handleFeedback("not_helpful")}
                    >
                      <ThumbsDown className="h-3.5 w-3.5" />
                      <span>Not helpful</span>
                    </Button>
                  </div>
                </>
              )}
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}
