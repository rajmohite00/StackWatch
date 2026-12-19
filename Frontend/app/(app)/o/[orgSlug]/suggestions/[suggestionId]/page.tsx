"use client";

import { DetailSkeleton } from "@/components/feedback/loading-skeletons";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeft, GitPullRequest, Loader2, ShieldAlert, XCircle } from "lucide-react";
import { toast } from "sonner";
import { DiffViewer } from "@/components/code/diff-viewer";
import { PullRequestStatusCard } from "@/components/code/pr-status-card";
import { ErrorState } from "@/components/feedback/error-state";
import { RelativeTime } from "@/components/feedback/relative-time";
import { TypedConfirmDialog } from "@/components/feedback/typed-confirm-dialog";
import { SafeMarkdown } from "@/components/incidents/safe-markdown";
import { ConfidenceBadge } from "@/components/status/confidence-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useActiveOrg } from "@/hooks/use-active-org";
import { ApiError } from "@/lib/api/errors";
import {
  approveCodeSuggestionPr,
  rejectCodeSuggestion,
  suggestionDetailQueryOptions,
  suggestionKeys,
  suggestionPrQueryOptions,
} from "@/lib/api/queries/suggestions";
import { can } from "@/lib/permissions";

const FAILURE_REASON_LABELS: Record<string, string> = {
  forbidden_path: "A proposed file matched a protected path (.github/workflows, lockfiles, or secrets).",
  snippet_not_found: "The proposed original snippet did not match the repository file at base SHA.",
  snippet_ambiguous: "The proposed original snippet matched multiple locations in the file.",
  too_large: "The proposed change exceeded the 300-line safety limit.",
  unknown_file: "A proposed edit targeted a file outside the allowed candidate set.",
  code_access_required: "Active source code access grant is missing or revoked.",
  no_candidate_files: "No eligible candidate source files were found for this hypothesis.",
  provider_timeout: "The AI provider timed out while generating this suggestion.",
  validation_failed: "The AI output failed structured validation.",
};

export default function CodeSuggestionDetailPage() {
  const params = useParams<{ orgSlug: string; suggestionId: string }>();
  const queryClient = useQueryClient();
  const { org } = useActiveOrg();

  const suggestionQuery = useQuery(suggestionDetailQueryOptions(params.suggestionId));
  const prQuery = useQuery(
    suggestionPrQueryOptions(params.suggestionId, Boolean(suggestionQuery.data))
  );
  const [rejectOpen, setRejectOpen] = useState(false);
  const [rejectReason, setRejectReason] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const [prConfirmOpen, setPrConfirmOpen] = useState(false);

  const approvePrMutation = useMutation({
    mutationFn: async () => {
      const s = suggestionQuery.data;
      if (!s || !s.diff_sha256) {
        throw new Error("Code suggestion diff is not ready yet.");
      }
      return approveCodeSuggestionPr(s.id, {
        diff_sha256: s.diff_sha256,
        confirm_repository_full_name: s.repository.full_name,
        draft: true,
      });
    },
    onSuccess: async () => {
      const s = suggestionQuery.data;
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: suggestionKeys.pr(params.suggestionId) }),
        queryClient.invalidateQueries({ queryKey: suggestionKeys.detail(params.suggestionId) }),
        ...(s
          ? [
              queryClient.invalidateQueries({
                queryKey: suggestionKeys.incidentList(s.incident_id),
              }),
            ]
          : []),
      ]);
      setPrConfirmOpen(false);
      toast.success("Draft pull request queued for creation");
    },
    onError: (err) => {
      toast.error(err instanceof ApiError ? err.message : "Failed to approve draft pull request.");
    },
  });

  if (suggestionQuery.isLoading) {
    return <DetailSkeleton />;
  }
  if (suggestionQuery.error || !suggestionQuery.data) {
    return (
      <ErrorState
        error={suggestionQuery.error ?? new Error("Code suggestion unavailable.")}
        onRetry={() => void suggestionQuery.refetch()}
      />
    );
  }

  const suggestion = suggestionQuery.data;
  const prProposal = prQuery.data ?? null;
  const canReject = can(org?.role, "generate_suggestions");
  const canApprovePr = can(org?.role, "approve_pr");
  const canClickApprovePr =
    canApprovePr &&
    suggestion.status === "ready" &&
    Boolean(suggestion.diff_sha256) &&
    (!prProposal || prProposal.status === "failed");

  async function handleConfirmReject(e: React.FormEvent) {
    e.preventDefault();
    setRejecting(true);
    try {
      await rejectCodeSuggestion(suggestion.id, rejectReason.trim() || null);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: suggestionKeys.detail(suggestion.id) }),
        queryClient.invalidateQueries({
          queryKey: suggestionKeys.incidentList(suggestion.incident_id),
        }),
      ]);
      setRejectOpen(false);
      setRejectReason("");
      toast.success("Code suggestion rejected");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to reject suggestion.");
    } finally {
      setRejecting(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <Link
          href={`/o/${params.orgSlug}/incidents/${suggestion.incident_id}`}
          className="inline-flex items-center gap-1.5 text-sm text-muted hover:text-text"
        >
          <ArrowLeft className="h-4 w-4" />
          <span>Back to incident</span>
        </Link>
      </div>

      <div
        role="note"
        className="flex items-start gap-3 rounded-xl border border-status-degraded/40 bg-status-degraded/10 p-4 text-sm text-text"
      >
        <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-status-degraded" />
        <p>
          Review carefully. StackWatch will only open a draft pull request after you approve.
          Nothing is merged or deployed automatically.
        </p>
      </div>

      <Card>
        <CardHeader className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <Badge
                variant={
                  suggestion.status === "ready" || suggestion.status === "pr_created"
                    ? "success"
                    : suggestion.status === "failed" || suggestion.status === "rejected"
                      ? "destructive"
                      : "secondary"
                }
              >
                {suggestion.status}
              </Badge>
              {suggestion.risk && <Badge variant="secondary">Risk: {suggestion.risk}</Badge>}
              {suggestion.confidence && <ConfidenceBadge confidence={suggestion.confidence} />}
            </div>
            <CardTitle className="text-lg">
              Code suggestion for {suggestion.repository.full_name}
            </CardTitle>
            <CardDescription className="flex flex-wrap gap-x-4 gap-y-1 font-mono text-xs">
              <span>base: {suggestion.base_sha.slice(0, 7)}</span>
              {suggestion.diff_sha256 && <span>sha256: {suggestion.diff_sha256.slice(0, 12)}</span>}
              <span>
                created <RelativeTime value={suggestion.created_at} />
              </span>
            </CardDescription>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {canReject &&
              suggestion.status !== "rejected" &&
              suggestion.status !== "pr_created" && (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setRejectOpen(true)}
                >
                  <XCircle className="h-4 w-4" />
                  <span>Reject</span>
                </Button>
              )}
            <Button
              type="button"
              size="sm"
              disabled={!canClickApprovePr || approvePrMutation.isPending}
              onClick={() => setPrConfirmOpen(true)}
              title={
                !canApprovePr
                  ? "Only organization admins or owners can approve pull requests."
                  : suggestion.status !== "ready"
                    ? "Pull requests can only be created from a ready suggestion."
                    : prProposal && prProposal.status !== "failed"
                      ? `Pull request is already ${prProposal.status}.`
                      : "Approve and open a draft pull request in GitHub."
              }
            >
              <GitPullRequest className="h-4 w-4" />
              <span>{prProposal && prProposal.status !== "failed" ? "PR Requested" : "Create draft Pull Request"}</span>
            </Button>
          </div>
        </CardHeader>

        <CardContent className="space-y-5">
          {suggestion.status === "generating" && (
            <div className="flex items-center gap-2.5 rounded-lg border border-border bg-background p-4 text-sm">
              <Loader2 className="h-4 w-4 animate-spin text-accent" />
              <span>
                Fetching files at commit <code>{suggestion.base_sha.slice(0, 7)}</code>… Generating
                suggestion…
              </span>
            </div>
          )}

          {suggestion.status === "failed" && (
            <div className="flex items-start gap-2.5 rounded-lg border border-status-down/30 bg-status-down/5 p-4 text-sm text-status-down">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>
                {FAILURE_REASON_LABELS[suggestion.failure_reason ?? ""] ??
                  `Suggestion generation failed (${suggestion.failure_reason ?? "unknown"}).`}
              </span>
            </div>
          )}

          {suggestion.rationale && (
            <div className="space-y-1.5">
              <h2 className="text-xs text-subtle">Rationale</h2>
              <SafeMarkdown content={suggestion.rationale} />
            </div>
          )}

          {(suggestion.files ?? []).length > 0 && (
            <DiffViewer files={suggestion.files ?? []} />
          )}

          {(suggestion.test_suggestions ?? []).length > 0 && (
            <div className="space-y-2 rounded-lg border border-border bg-background p-4">
              <h2 className="text-xs text-subtle">
                Suggested verification tests
              </h2>
              <ul className="list-disc space-y-1 pl-5 text-sm text-text">
                {(suggestion.test_suggestions ?? []).map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>
          )}
        </CardContent>
      </Card>

      {prProposal && <PullRequestStatusCard proposal={prProposal} />}

      <TypedConfirmDialog
        open={prConfirmOpen}
        onOpenChange={setPrConfirmOpen}
        title="Approve and create draft pull request"
        description={`This creates branch stackwatch/suggestion-${suggestion.id.slice(0, 8)} and opens a DRAFT pull request in ${suggestion.repository.full_name}. StackWatch will never merge or deploy automatically.`}
        expectedText={suggestion.repository.full_name}
        confirmLabel="Create draft Pull Request"
        loading={approvePrMutation.isPending}
        onConfirm={async () => {
          await approvePrMutation.mutateAsync();
        }}
      />

      <Dialog open={rejectOpen} onOpenChange={setRejectOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Reject code suggestion</DialogTitle>
            <DialogDescription>
              Mark this suggestion as rejected and record an optional note on the incident timeline.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={(e) => void handleConfirmReject(e)} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="reject-reason">Reason (optional)</Label>
              <Textarea
                id="reject-reason"
                value={rejectReason}
                onChange={(e) => setRejectReason(e.target.value)}
                placeholder="Explain why this change should not be applied…"
                rows={3}
                maxLength={500}
              />
            </div>
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                onClick={() => setRejectOpen(false)}
                disabled={rejecting}
              >
                Cancel
              </Button>
              <Button type="submit" variant="destructive" disabled={rejecting}>
                {rejecting && <Spinner />}
                {rejecting ? "Rejecting…" : "Reject suggestion"}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
