"use client";

import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  AlertCircle,
  CheckCircle2,
  Circle,
  Clock,
  Loader2,
  SkipForward,
  Sparkles,
  XCircle,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import {
  flowExecutionQueryOptions,
  STEP_TYPE_LABELS,
  type FlowExecutionRead,
  type FlowStepStatus,
} from "@/lib/api/queries/flows";
import { cn } from "@/lib/utils";

function formatElapsed(ms: number): string {
  if (ms < 1000) return `${ms}ms`;
  const seconds = ms / 1000;
  if (seconds < 60) return `${seconds.toFixed(1)}s`;
  const mins = Math.floor(seconds / 60);
  const rem = Math.round(seconds % 60);
  return `${mins}m ${rem}s`;
}

function StepIcon({ status }: { status: FlowStepStatus }) {
  switch (status) {
    case "passed":
      return <CheckCircle2 className="h-4 w-4 shrink-0 text-status-up" />;
    case "running":
      return <Loader2 className="h-4 w-4 shrink-0 animate-spin text-accent" />;
    case "failed":
      return <XCircle className="h-4 w-4 shrink-0 text-status-down" />;
    case "skipped":
      return <SkipForward className="h-4 w-4 shrink-0 text-subtle" />;
    default:
      return <Circle className="h-4 w-4 shrink-0 text-border-strong" />;
  }
}

export function FlowExecutionPanel({
  executionId,
  initialExecution,
  onCompleted,
}: {
  executionId: string;
  initialExecution?: FlowExecutionRead;
  onCompleted?: (exec: FlowExecutionRead) => void;
}) {
  const query = useQuery({
    ...flowExecutionQueryOptions(executionId),
    initialData: initialExecution,
  });
  const execution = query.data;
  const isLive =
    !execution || execution.status === "queued" || execution.status === "running";

  const [elapsedMs, setElapsedMs] = useState(0);

  useEffect(() => {
    if (!execution) return;
    if (!isLive) {
      setElapsedMs(execution.duration_ms ?? 0);
      onCompleted?.(execution);
      return;
    }
    const anchor = new Date(execution.started_at ?? execution.created_at).getTime();
    const update = () => setElapsedMs(Math.max(0, Date.now() - anchor));
    update();
    const timer = window.setInterval(update, 500);
    return () => window.clearInterval(timer);
  }, [execution, isLive, onCompleted]);

  if (!execution) {
    return (
      <div className="flex items-center gap-2 py-8 text-sm text-muted">
        <Loader2 className="h-4 w-4 animate-spin" />
        Loading execution progress...
      </div>
    );
  }

  const progressPct =
    execution.total_steps > 0
      ? Math.round((execution.completed_steps / execution.total_steps) * 100)
      : 0;

  const statusTone =
    execution.status === "passed"
      ? "border-status-up/30 bg-status-up-soft text-status-up"
      : execution.status === "failed" || execution.status === "error"
        ? "border-status-down/30 bg-status-down-soft text-status-down"
        : "border-accent/30 bg-accent-soft text-accent";

  const statusLabel =
    execution.status === "queued"
      ? execution.runner_mode === "github_actions"
        ? "Starting cloud browser runner..."
        : "Queued for browser..."
      : execution.status === "running"
        ? execution.current_step_name
          ? `Running: ${execution.current_step_name}`
          : "Running flow steps..."
        : execution.status === "passed"
          ? "Flow passed"
          : execution.status === "error"
            ? "Runner error"
            : `Failed at step ${execution.failed_step_order ?? ""}`;

  const consoleErrors = execution.diagnostics?.console_errors ?? [];
  const pageErrors = execution.diagnostics?.page_errors ?? [];
  const blockedRequests = execution.diagnostics?.blocked_requests ?? [];
  const aiSummary =
    execution.ai_analysis && typeof execution.ai_analysis.summary === "string"
      ? execution.ai_analysis.summary
      : null;

  return (
    <div className="space-y-4">
      <div className={cn("rounded-lg border px-4 py-3", statusTone)}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-sm font-medium">
            {isLive ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : execution.status === "passed" ? (
              <CheckCircle2 className="h-4 w-4" />
            ) : (
              <AlertCircle className="h-4 w-4" />
            )}
            <span>{statusLabel}</span>
          </div>
          <div className="flex items-center gap-3 text-xs tabular-nums">
            <span className="inline-flex items-center gap-1">
              <Clock className="h-3.5 w-3.5" />
              {formatElapsed(isLive ? elapsedMs : execution.duration_ms ?? elapsedMs)}
            </span>
            <Badge variant="secondary" className="border border-current/25 bg-transparent text-current">
              {execution.completed_steps}/{execution.total_steps} steps
            </Badge>
          </div>
        </div>
        <div className="mt-2.5 h-1.5 w-full overflow-hidden rounded-full bg-current/15">
          <div
            className="h-full rounded-full bg-current transition-all duration-300"
            style={{ width: `${execution.status === "passed" ? 100 : progressPct}%` }}
          />
        </div>
      </div>

      {execution.error_message && (
        <div className="rounded-lg border border-status-down/30 bg-status-down-soft p-3 text-xs text-status-down">
          <p className="font-medium">Failure reason</p>
          <p className="mt-1 whitespace-pre-wrap break-words font-mono">{execution.error_message}</p>
        </div>
      )}

      <div className="divide-y divide-border rounded-lg border border-border bg-surface">
        {execution.steps.map((step) => (
          <div
            key={step.id}
            className={cn(
              "flex items-start justify-between gap-3 px-3.5 py-2.5 text-sm",
              step.status === "running" && "bg-accent-soft/40",
              step.status === "failed" && "bg-status-down-soft/50"
            )}
          >
            <div className="flex min-w-0 items-start gap-2.5">
              <div className="mt-0.5">
                <StepIcon status={step.status} />
              </div>
              <div className="min-w-0">
                <p className="font-medium text-text">
                  <span className="mr-1.5 text-subtle tabular-nums">{step.step_order}.</span>
                  {step.step_name}
                </p>
                <p className="text-xs text-subtle">
                  {STEP_TYPE_LABELS[step.step_type]}
                  {step.page_url ? ` · ${step.page_url}` : ""}
                </p>
                {step.error_message && (
                  <p className="mt-1 break-words font-mono text-xs text-status-down">
                    {step.error_message}
                  </p>
                )}
              </div>
            </div>
            <span className="shrink-0 text-xs text-muted tabular-nums">
              {step.status === "running"
                ? "Running..."
                : step.duration_ms !== null
                  ? formatElapsed(step.duration_ms)
                  : step.status === "skipped"
                    ? "Skipped"
                    : "Pending"}
            </span>
          </div>
        ))}
      </div>

      {aiSummary && (
        <div className="rounded-lg border border-accent/30 bg-accent-soft/60 p-3 text-xs text-text">
          <p className="flex items-center gap-1.5 font-medium text-accent">
            <Sparkles className="h-3.5 w-3.5" />
            AI Failure Explanation
          </p>
          <p className="mt-1 whitespace-pre-wrap text-muted">{aiSummary}</p>
        </div>
      )}

      {(consoleErrors.length > 0 || pageErrors.length > 0 || blockedRequests.length > 0) && (
        <div className="space-y-2 rounded-lg border border-border bg-surface-raised p-3 text-xs">
          <p className="font-medium text-text">Safe Diagnostics</p>
          {pageErrors.length > 0 && (
            <div>
              <p className="text-muted">Page errors:</p>
              <ul className="mt-0.5 list-disc space-y-0.5 pl-4 font-mono text-status-down">
                {pageErrors.map((err, i) => (
                  <li key={i}>{err}</li>
                ))}
              </ul>
            </div>
          )}
          {consoleErrors.length > 0 && (
            <div>
              <p className="text-muted">Console errors:</p>
              <ul className="mt-0.5 list-disc space-y-0.5 pl-4 font-mono text-muted">
                {consoleErrors.map((err, i) => (
                  <li key={i}>{err}</li>
                ))}
              </ul>
            </div>
          )}
          {blockedRequests.length > 0 && (
            <div>
              <p className="text-muted">Blocked unsafe requests:</p>
              <ul className="mt-0.5 list-disc space-y-0.5 pl-4 font-mono text-status-degraded">
                {blockedRequests.map((msg, i) => (
                  <li key={i}>{msg}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
