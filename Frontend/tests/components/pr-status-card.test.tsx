import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { PullRequestStatusCard } from "@/components/code/pr-status-card";
import type { PullRequestProposalRead } from "@/lib/api/queries/suggestions";

const BASE_PROPOSAL: PullRequestProposalRead = {
  id: "11111111-1111-1111-1111-111111111111",
  code_suggestion_id: "22222222-2222-2222-2222-222222222222",
  status: "open",
  branch_name: "stackwatch/suggestion-22222222",
  github_pr_number: 42,
  github_pr_url: "https://github.com/acme/checkout-api/pull/42",
  head_sha: "5555555555555555555555555555555555555555",
  approved_by_user_id: "33333333-3333-3333-3333-333333333333",
  approved_by_name: "Org Admin",
  approved_at: "2026-12-06T12:00:00Z",
  approved_diff_sha256: "a".repeat(64),
  checks_status: "success",
  merge_commit_sha: null,
  verification_status: "not_started",
  verification_deployment_id: null,
  verification_window_ends_at: null,
  verification_details: {},
  error_code: null,
  created_at: "2026-12-06T12:00:00Z",
};

describe("PullRequestStatusCard", () => {
  it("renders open draft PR metadata, GitHub link, and passing checks badge", () => {
    render(<PullRequestStatusCard proposal={BASE_PROPOSAL} />);

    expect(screen.getByText("PR: open")).toBeInTheDocument();
    expect(screen.getByText("Checks: success")).toBeInTheDocument();
    const link = screen.getByRole("link", { name: /Open PR #42 on GitHub/i });
    expect(link).toHaveAttribute("href", "https://github.com/acme/checkout-api/pull/42");
    expect(screen.getByText(/stackwatch\/suggestion-22222222/)).toBeInTheDocument();
  });

  it("renders verified status banner and base_changed failure alert", () => {
    const { rerender } = render(
      <PullRequestStatusCard
        proposal={{
          ...BASE_PROPOSAL,
          status: "merged",
          merge_commit_sha: "6".repeat(40),
          verification_status: "verified",
        }}
      />
    );
    expect(screen.getByText("Verification: verified")).toBeInTheDocument();
    expect(screen.getByText(/Fix verified:/i)).toBeInTheDocument();

    rerender(
      <PullRequestStatusCard
        proposal={{
          ...BASE_PROPOSAL,
          status: "failed",
          error_code: "base_changed",
        }}
      />
    );
    expect(screen.getByText("PR: failed")).toBeInTheDocument();
    expect(screen.getByText(/default branch moved ahead/i)).toBeInTheDocument();
  });
});
