"use client";

import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { Printer } from "lucide-react";
import { ErrorState } from "@/components/feedback/error-state";
import { SafeMarkdown } from "@/components/incidents/safe-markdown";
import { ConfidenceBadge } from "@/components/status/confidence-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { incidentReportJsonQueryOptions } from "@/lib/api/queries/ai";
import { formatDurationSeconds } from "@/lib/format/duration";
import { formatAbsoluteTime } from "@/lib/format/time";

export default function PrintableIncidentReportPage() {
  const params = useParams<{ incidentId: string }>();
  const reportQuery = useQuery(incidentReportJsonQueryOptions(params.incidentId));

  if (reportQuery.isLoading) {
    return (
      <div className="mx-auto max-w-4xl space-y-4 p-8">
        <Skeleton className="h-10 w-72" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  if (reportQuery.error || !reportQuery.data) {
    return (
      <div className="mx-auto max-w-3xl p-8">
        <ErrorState
          error={reportQuery.error ?? new Error("Report unavailable.")}
          onRetry={() => void reportQuery.refetch()}
        />
      </div>
    );
  }

  const report = reportQuery.data;

  return (
    <main className="mx-auto max-w-4xl space-y-6 bg-background p-6 text-text sm:p-10 print:bg-white print:p-0 print:text-black">
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-border pb-4">
        <div className="space-y-1">
          <p className="text-xs font-medium uppercase tracking-wider text-muted">
            StackWatch Incident Report
          </p>
          <h1 className="text-2xl font-semibold tracking-tight">{report.title}</h1>
          <p className="text-sm text-muted">
            Project: {report.project_name}
            {report.monitor_name ? ` · Monitor: ${report.monitor_name}` : ""} · Severity:{" "}
            {report.severity} · Status: {report.status}
          </p>
        </div>
        <Button
          type="button"
          size="sm"
          onClick={() => window.print()}
          className="print:hidden"
        >
          <Printer className="h-4 w-4" />
          <span>Print / Save PDF</span>
        </Button>
      </div>

      <section className="grid gap-3 rounded-lg border border-border bg-surface p-4 text-xs sm:grid-cols-4">
        <div>
          <p className="text-muted">Opened</p>
          <p className="font-medium">{formatAbsoluteTime(report.opened_at)}</p>
        </div>
        <div>
          <p className="text-muted">Acknowledged</p>
          <p className="font-medium">
            {report.acknowledged_at ? formatAbsoluteTime(report.acknowledged_at) : "—"}
          </p>
        </div>
        <div>
          <p className="text-muted">Resolved</p>
          <p className="font-medium">
            {report.resolved_at ? formatAbsoluteTime(report.resolved_at) : "—"}
          </p>
        </div>
        <div>
          <p className="text-muted">Duration</p>
          <p className="font-medium">{formatDurationSeconds(report.duration_seconds)}</p>
        </div>
      </section>

      <section className="space-y-2">
        <div className="flex items-center gap-2">
          <h2 className="text-base font-semibold">Summary</h2>
          <Badge variant="secondary">AI-generated</Badge>
        </div>
        <SafeMarkdown content={report.ai_summary} />
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold">Impact</h2>
        <SafeMarkdown content={report.impact.ai_impact_summary} className="text-sm text-muted" />
        <p className="text-xs text-muted">
          Measured during incident: {report.impact.total_checks} total checks,{" "}
          {report.impact.failed_checks} failed
          {report.impact.uptime_pct !== null
            ? `, ${report.impact.uptime_pct.toFixed(2)}% uptime`
            : ""}
          .
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold">Timeline</h2>
        <ul className="space-y-1.5 text-sm">
          {report.timeline.map((entry, idx) => (
            <li key={idx} className="flex flex-wrap gap-2">
              <span className="font-mono text-xs text-muted">
                {formatAbsoluteTime(entry.timestamp)}
              </span>
              <span className="font-medium">{entry.kind}</span>
              {entry.actor_name && <span className="text-muted">({entry.actor_name})</span>}
              <span>— {entry.summary}</span>
            </li>
          ))}
        </ul>
      </section>

      <section className="space-y-3">
        <div className="flex items-center gap-2">
          <h2 className="text-base font-semibold">Possible causes</h2>
          <Badge variant="secondary">AI-generated</Badge>
        </div>
        <div className="space-y-3">
          {report.possible_causes.map((hyp, idx) => (
            <div key={idx} className="space-y-1.5 rounded-lg border border-border p-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-sm font-medium">
                  {idx + 1}. {hyp.title}
                </p>
                <ConfidenceBadge confidence={hyp.confidence} />
              </div>
              <SafeMarkdown content={hyp.explanation} className="text-xs text-muted" />
              <p className="font-mono text-[11px] text-muted">
                Cited evidence: {hyp.evidence_ids.join(", ")}
              </p>
            </div>
          ))}
        </div>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold">Deployment correlation</h2>
        <p className="text-sm">
          <Badge variant="secondary" className="mr-2">
            {report.deployment_correlation.assessment}
          </Badge>
          {report.deployment_correlation.reasoning}
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold">Actions taken</h2>
        {report.actions_taken.length > 0 ? (
          <ul className="list-disc space-y-1 pl-5 text-sm">
            {report.actions_taken.map((entry, idx) => (
              <li key={idx}>
                <span className="font-mono text-xs text-muted">
                  {formatAbsoluteTime(entry.timestamp)}
                </span>{" "}
                {entry.actor_name ? `${entry.actor_name}: ` : ""}
                {entry.summary}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted">No manual actions or notes recorded.</p>
        )}
      </section>

      <section className="space-y-2">
        <div className="flex items-center gap-2">
          <h2 className="text-base font-semibold">Recommended follow-ups</h2>
          <Badge variant="secondary">AI-generated</Badge>
        </div>
        {report.recommended_follow_ups.length > 0 ? (
          <ul className="space-y-1.5 text-sm">
            {report.recommended_follow_ups.map((act, idx) => (
              <li key={idx}>
                <strong>
                  [{act.priority}] {act.title}
                </strong>{" "}
                ({act.evidence_ids.join(", ")}): {act.description}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted">None recorded.</p>
        )}
      </section>

      {report.missing_evidence.length > 0 && (
        <section className="space-y-1.5">
          <h2 className="text-base font-semibold">Missing evidence</h2>
          <ul className="list-disc space-y-1 pl-5 text-sm text-muted">
            {report.missing_evidence.map((gap, idx) => (
              <li key={idx}>{gap}</li>
            ))}
          </ul>
        </section>
      )}

      <footer className="border-t border-border pt-4 text-xs text-muted">
        Generated by StackWatch on {formatAbsoluteTime(report.generated_at)}. {report.disclaimer}
      </footer>
    </main>
  );
}
