"use client";

import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Clock,
  Code2,
  GitMerge,
  GitPullRequest,
  MessageSquare,
  Rocket,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { RelativeTime } from "@/components/feedback/relative-time";
import type { IncidentEventRead } from "@/lib/api/queries/incidents";

function renderEventMeta(ev: IncidentEventRead) {
  switch (ev.kind) {
    case "opened":
      return {
        icon: AlertTriangle,
        color: "border-status-down/40 bg-status-down/10 text-status-down",
        title: "Incident opened",
      };
    case "failure_continued":
      return {
        icon: Clock,
        color: "border-status-degraded/40 bg-status-degraded/10 text-status-degraded",
        title: "Failure persisted",
      };
    case "acknowledged":
      return {
        icon: Check,
        color: "border-status-degraded/40 bg-status-degraded/10 text-status-degraded",
        title: ev.actor_name ? `Acknowledged by ${ev.actor_name}` : "Acknowledged",
      };
    case "resolved":
      return {
        icon: CheckCircle2,
        color: "border-status-up/40 bg-status-up/10 text-status-up",
        title: ev.actor_name
          ? `Resolved by ${ev.actor_name}`
          : ev.data?.resolution === "auto"
            ? "Automatically resolved"
            : "Incident resolved",
      };
    case "note":
      return {
        icon: MessageSquare,
        color: "border-border bg-background text-text",
        title: ev.actor_name ? `${ev.actor_name} added a note` : "Note added",
      };
    case "deployment_correlated":
      return {
        icon: Rocket,
        color: "border-accent/40 bg-accent/10 text-accent",
        title: "Correlated with recent deployment",
      };
    case "analysis_completed":
      return {
        icon: Sparkles,
        color: "border-accent/40 bg-accent/10 text-accent",
        title: "AI analysis completed",
      };
    case "analysis_skipped_limit":
      return {
        icon: Clock,
        color: "border-status-degraded/40 bg-status-degraded/10 text-status-degraded",
        title: "Auto AI analysis skipped (daily org limit reached)",
      };
    case "suggestion_generated":
      return {
        icon: Code2,
        color: "border-accent/40 bg-accent/10 text-accent",
        title: "Code suggestion generated",
      };
    case "suggestion_rejected":
      return {
        icon: Code2,
        color: "border-border bg-background text-muted",
        title: ev.actor_name
          ? `Code suggestion rejected by ${ev.actor_name}`
          : "Code suggestion rejected",
      };
    case "pr_approved":
      return {
        icon: GitPullRequest,
        color: "border-accent/40 bg-accent/10 text-accent",
        title: ev.actor_name
          ? `Draft PR approved by ${ev.actor_name}`
          : "Draft PR approved",
      };
    case "pr_created":
      return {
        icon: GitPullRequest,
        color: "border-status-up/40 bg-status-up/10 text-status-up",
        title: "Draft pull request opened",
      };
    case "pr_merged":
      return {
        icon: GitMerge,
        color: "border-status-up/40 bg-status-up/10 text-status-up",
        title: "Pull request merged in GitHub",
      };
    case "pr_verified":
      return {
        icon: ShieldCheck,
        color: "border-status-up/40 bg-status-up/10 text-status-up",
        title: "Post-fix health verification evaluated",
      };
    default:
      return {
        icon: Clock,
        color: "border-border bg-background text-muted",
        title: ev.kind.replace(/_/g, " "),
      };
  }
}

function formatEventDetails(ev: IncidentEventRead): string | null {
  const data = ev.data ?? {};
  if (typeof data.note === "string" && data.note) {
    return data.note;
  }
  if (typeof data.reason === "string" && data.reason) {
    return data.reason;
  }
  const parts: string[] = [];
  if (typeof data.status_code === "number") {
    parts.push(`HTTP ${data.status_code}`);
  }
  if (typeof data.error_kind === "string" && data.error_kind) {
    parts.push(data.error_kind);
  }
  if (typeof data.consecutive_failures === "number") {
    parts.push(`${data.consecutive_failures} consecutive failure(s)`);
  }
  if (typeof data.days_remaining === "number") {
    parts.push(`${data.days_remaining} day(s) remaining`);
  }
  if (typeof data.validation_error === "string" && data.validation_error) {
    parts.push(data.validation_error);
  }
  if (typeof data.github_pr_number === "number") {
    parts.push(`PR #${data.github_pr_number}`);
  }
  if (typeof data.branch_name === "string" && data.branch_name) {
    parts.push(data.branch_name);
  }
  if (typeof data.verification_status === "string" && data.verification_status) {
    parts.push(`status: ${data.verification_status.replace(/_/g, " ")}`);
  }
  return parts.length > 0 ? parts.join(" • ") : null;
}

export function IncidentTimeline({ events }: { events: IncidentEventRead[] }) {
  if (events.length === 0) {
    return <p className="text-sm text-muted">No timeline events recorded yet.</p>;
  }

  return (
    <ol className="space-y-4">
      {events.map((ev, index) => {
        const meta = renderEventMeta(ev);
        const Icon = meta.icon;
        const details = formatEventDetails(ev);
        const isLast = index === events.length - 1;
        return (
          <li key={ev.id} className="relative flex gap-3.5">
            {!isLast && (
              <span
                aria-hidden="true"
                className="absolute left-3.5 top-8 h-[calc(100%-0.5rem)] w-px bg-border"
              />
            )}
            <div
              className={`relative z-10 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border ${meta.color}`}
            >
              <Icon className="h-3.5 w-3.5" />
            </div>
            <div className="min-w-0 flex-1 space-y-1 pb-2">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <p className="text-sm font-medium text-text">{meta.title}</p>
                <span className="text-xs text-muted">
                  <RelativeTime value={ev.created_at} />
                </span>
              </div>
              {details && (
                <p className="whitespace-pre-wrap rounded-md border border-border bg-background px-3 py-2 text-xs text-text">
                  {details}
                </p>
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
