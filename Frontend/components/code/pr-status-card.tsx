"use client";

import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  ExternalLink,
  GitMerge,
  GitPullRequest,
  Loader2,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { RelativeTime } from "@/components/feedback/relative-time";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { PullRequestProposalRead } from "@/lib/api/queries/suggestions";

const PR_ERROR_MESSAGES: Record<string, string> = {
  base_changed:
    "The repository default branch moved ahead of this suggestion's base commit. Generate a new code suggestion to rebase the patch.",
  branch_exists: "The target branch already exists in GitHub with unexpected history.",
  code_access_write_required:
    "Read/write code access is required before opening a draft pull request. Update Source Code Access in project settings.",
  provider_timeout: "GitHub API timed out while creating the draft pull request.",
  pr_creation_failed: "GitHub rejected draft pull request creation.",
};

function prStatusBadgeVariant(status: PullRequestProposalRead["status"]) {
  if (status === "merged" || status === "open") return "success" as const;
  if (status === "failed" || status === "closed") return "destructive" as const;
  return "secondary" as const;
}

function checksBadgeVariant(status: PullRequestProposalRead["checks_status"]) {
  if (status === "success") return "success" as const;
  if (status === "failure") return "destructive" as const;
  return "secondary" as const;
}

function verificationBadgeVariant(status: PullRequestProposalRead["verification_status"]) {
  if (status === "verified") return "success" as const;
  if (status === "not_verified") return "destructive" as const;
  return "secondary" as const;
}

export function PullRequestStatusCard({ proposal }: { proposal: PullRequestProposalRead }) {
  const details = (proposal.verification_details ?? {}) as Record<string, unknown>;
  const reason = typeof details.reason === "string" ? details.reason : null;

  return (
    <Card>
      <CardHeader className="flex flex-col justify-between gap-3 sm:flex-row sm:items-start">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            {proposal.status === "merged" ? (
              <GitMerge className="h-4 w-4 text-status-up" />
            ) : proposal.status === "creating" ? (
              <Loader2 className="h-4 w-4 animate-spin text-accent" />
            ) : (
              <GitPullRequest className="h-4 w-4 text-accent" />
            )}
            <CardTitle className="text-base">Draft Pull Request & Fix Verification</CardTitle>
            <Badge variant={prStatusBadgeVariant(proposal.status)}>PR: {proposal.status}</Badge>
            <Badge variant={checksBadgeVariant(proposal.checks_status)}>
              Checks: {proposal.checks_status}
            </Badge>
            <Badge variant={verificationBadgeVariant(proposal.verification_status)}>
              Verification: {proposal.verification_status.replace("_", " ")}
            </Badge>
          </div>
          <CardDescription className="flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-xs">
            <span>branch: {proposal.branch_name}</span>
            {proposal.head_sha && <span>head: {proposal.head_sha.slice(0, 7)}</span>}
            {proposal.merge_commit_sha && (
              <span>merge: {proposal.merge_commit_sha.slice(0, 7)}</span>
            )}
            <span>
              approved {proposal.approved_by_name ? `by ${proposal.approved_by_name} ` : ""}
              <RelativeTime value={proposal.approved_at} />
            </span>
          </CardDescription>
        </div>

        {proposal.github_pr_url && proposal.github_pr_number && (
          <a
            href={proposal.github_pr_url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 rounded-md border border-border bg-background px-3 py-1.5 text-xs font-medium text-text hover:bg-surface"
          >
            <span>Open PR #{proposal.github_pr_number} on GitHub</span>
            <ExternalLink className="h-3.5 w-3.5" />
          </a>
        )}
      </CardHeader>

      <CardContent className="space-y-3 text-sm">
        {proposal.status === "failed" && proposal.error_code && (
          <div className="flex items-start gap-2.5 rounded-lg border border-status-down/30 bg-status-down/5 p-3 text-status-down">
            <XCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>
              {PR_ERROR_MESSAGES[proposal.error_code] ??
                `Pull request creation failed (${proposal.error_code}).`}
            </span>
          </div>
        )}

        {proposal.status === "merged" && proposal.verification_status === "pending" && (
          <div className="flex items-start gap-2.5 rounded-lg border border-border bg-background p-3 text-muted">
            <Clock className="mt-0.5 h-4 w-4 shrink-0 text-accent" />
            <span>
              {proposal.verification_window_ends_at
                ? "Deployment matched. Observing 60-minute post-fix live monitor window…"
                : "Merged in GitHub. Waiting for a succeeding deployment containing this merge commit…"}
            </span>
          </div>
        )}

        {proposal.verification_status === "verified" && (
          <div className="flex items-start gap-2.5 rounded-lg border border-status-up/30 bg-status-up/5 p-3 text-status-up">
            <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0" />
            <span>
              Fix verified: post-deployment checks stayed healthy across the 60-minute observation
              window.
            </span>
          </div>
        )}

        {proposal.verification_status === "not_verified" && (
          <div className="flex items-start gap-2.5 rounded-lg border border-status-down/30 bg-status-down/5 p-3 text-status-down">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>
              Fix not verified: monitor errors, latency regression, or downtime persisted during the
              post-deployment window.
            </span>
          </div>
        )}

        {proposal.verification_status === "inconclusive" && (
          <div className="flex items-start gap-2.5 rounded-lg border border-border bg-background p-3 text-muted">
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
            <span>
              Fix verification inconclusive
              {reason ? ` (${reason.replace(/_/g, " ")})` : ""}.
            </span>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
