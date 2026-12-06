import { queryOptions } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";

export type CodeSuggestionRead = components["schemas"]["CodeSuggestionRead"];
export type CodeSuggestionSummaryRead = components["schemas"]["CodeSuggestionSummaryRead"];
export type SuggestionFileDiff = components["schemas"]["SuggestionFileDiff"];
export type DiffHunk = components["schemas"]["DiffHunk"];
export type DiffLine = components["schemas"]["DiffLine"];
export type SuggestionStatus = components["schemas"]["SuggestionStatus"];
export type RiskLevel = components["schemas"]["RiskLevel"];
export type PullRequestProposalRead = components["schemas"]["PullRequestProposalRead"];
export type PullRequestCreateRequest = components["schemas"]["PullRequestCreateRequest"];
export type PullRequestStatus = components["schemas"]["PullRequestStatus"];
export type PrChecksStatus = components["schemas"]["PrChecksStatus"];
export type VerificationStatus = components["schemas"]["VerificationStatus"];

export const suggestionKeys = {
  incidentList: (incidentId: string) => ["incident", incidentId, "code-suggestions"] as const,
  detail: (suggestionId: string) => ["code-suggestion", suggestionId] as const,
  pr: (suggestionId: string) => ["code-suggestion", suggestionId, "pull-request"] as const,
};

export const incidentSuggestionsQueryOptions = (incidentId: string) =>
  queryOptions({
    queryKey: suggestionKeys.incidentList(incidentId),
    queryFn: () =>
      apiFetch<{ data: CodeSuggestionSummaryRead[] }>(
        `/incidents/${incidentId}/code-suggestions`
      ).then((r) => r.data),
    refetchInterval: (query) => {
      const items = query.state.data ?? [];
      return items.some((s) => s.status === "generating") ? 3_000 : 30_000;
    },
  });

export const suggestionDetailQueryOptions = (suggestionId: string) =>
  queryOptions({
    queryKey: suggestionKeys.detail(suggestionId),
    queryFn: () =>
      apiFetch<{ data: CodeSuggestionRead }>(`/code-suggestions/${suggestionId}`).then(
        (r) => r.data
      ),
    refetchInterval: (query) => (query.state.data?.status === "generating" ? 3_000 : false),
  });

export async function generateCodeSuggestion(
  analysisId: string,
  hypothesisIndex: number
): Promise<CodeSuggestionRead> {
  const res = await apiFetch<{ data: CodeSuggestionRead }>(
    `/analyses/${analysisId}/code-suggestions`,
    {
      method: "POST",
      body: { hypothesis_index: hypothesisIndex },
    }
  );
  return res.data;
}

export async function rejectCodeSuggestion(
  suggestionId: string,
  reason?: string | null
): Promise<CodeSuggestionRead> {
  const res = await apiFetch<{ data: CodeSuggestionRead }>(
    `/code-suggestions/${suggestionId}/reject`,
    {
      method: "POST",
      body: { reason: reason ?? null },
    }
  );
  return res.data;
}

export const suggestionPrQueryOptions = (suggestionId: string, enabled = true) =>
  queryOptions({
    queryKey: suggestionKeys.pr(suggestionId),
    enabled,
    queryFn: () =>
      apiFetch<{ data: PullRequestProposalRead | null }>(
        `/code-suggestions/${suggestionId}/pull-request`
      ).then((r) => r.data),
    refetchInterval: (query) => {
      const pr = query.state.data;
      if (!pr) return false;
      if (pr.status === "creating") return 3_000;
      if (pr.status === "open" || (pr.status === "merged" && pr.verification_status === "pending")) {
        return 15_000;
      }
      return false;
    },
  });

export async function approveCodeSuggestionPr(
  suggestionId: string,
  payload: PullRequestCreateRequest
): Promise<PullRequestProposalRead> {
  const res = await apiFetch<{ data: PullRequestProposalRead }>(
    `/code-suggestions/${suggestionId}/pull-request`,
    {
      method: "POST",
      body: payload,
    }
  );
  return res.data;
}
