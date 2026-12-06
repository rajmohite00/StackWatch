"use client";

import Link from "next/link";
import { ExternalLink, GitCommitHorizontal } from "lucide-react";
import { RelativeTime } from "@/components/feedback/relative-time";
import { VerdictBadge, type VerdictValue } from "@/components/status/verdict-badge";
import { Badge } from "@/components/ui/badge";
import type { DeploymentRead, DeploymentStatus } from "@/lib/api/queries/deployments";

const STATUS_BADGE: Record<
  DeploymentStatus,
  { label: string; variant: "success" | "destructive" | "warning" | "secondary" }
> = {
  success: { label: "Succeeded", variant: "success" },
  failure: { label: "Failed", variant: "destructive" },
  error: { label: "Error", variant: "destructive" },
  in_progress: { label: "In progress", variant: "warning" },
  pending: { label: "Pending", variant: "secondary" },
  inactive: { label: "Inactive", variant: "secondary" },
};

const SOURCE_LABELS: Record<string, string> = {
  github_deployment: "GitHub deployment",
  workflow_run: "GitHub Actions",
  push: "Push (inferred)",
  api: "CI API",
};

export function DeploymentStatusBadge({ status }: { status: DeploymentStatus }) {
  const cfg = STATUS_BADGE[status] ?? STATUS_BADGE.pending;
  return <Badge variant={cfg.variant}>{cfg.label}</Badge>;
}

export function DeploymentRow({
  deployment,
  orgSlug,
}: {
  deployment: DeploymentRead;
  orgSlug: string;
}) {
  const shortSha = deployment.commit_sha ? deployment.commit_sha.slice(0, 7) : null;
  return (
    <div className="flex flex-col justify-between gap-3 rounded-lg border border-border bg-surface p-4 sm:flex-row sm:items-center">
      <div className="min-w-0 space-y-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <DeploymentStatusBadge status={deployment.status} />
          <Badge variant="default">{deployment.environment}</Badge>
          <Badge variant="secondary">
            {SOURCE_LABELS[deployment.source] ?? deployment.source}
          </Badge>
          {deployment.verdict && (
            <VerdictBadge verdict={deployment.verdict as VerdictValue} />
          )}
          {deployment.ref && (
            <span className="font-mono text-xs text-muted">{deployment.ref}</span>
          )}
        </div>
        <Link
          href={`/o/${orgSlug}/projects/${deployment.project_id}/deployments/${deployment.id}`}
          className="block truncate text-sm font-medium text-text hover:text-accent hover:underline"
        >
          {deployment.commit_message || `Deployment ${deployment.external_id}`}
        </Link>
        <div className="flex flex-wrap items-center gap-3 text-xs text-muted">
          {shortSha && (
            <span className="inline-flex items-center gap-1 font-mono">
              <GitCommitHorizontal className="h-3.5 w-3.5" />
              {shortSha}
            </span>
          )}
          {deployment.commit_author && <span>by {deployment.commit_author}</span>}
          {deployment.html_url && (
            <a
              href={deployment.html_url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-accent hover:underline"
            >
              <span>External run</span>
              <ExternalLink className="h-3 w-3" />
            </a>
          )}
        </div>
      </div>

      <div className="shrink-0 text-left text-xs text-muted sm:text-right">
        <RelativeTime value={deployment.finished_at ?? deployment.started_at} />
      </div>
    </div>
  );
}
