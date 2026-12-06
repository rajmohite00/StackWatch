import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { VerdictBadge } from "@/components/status/verdict-badge";

describe("VerdictBadge", () => {
  it("renders human-readable verdict labels", () => {
    render(
      <>
        <VerdictBadge verdict="improved" />
        <VerdictBadge verdict="unchanged" />
        <VerdictBadge verdict="regressed" />
        <VerdictBadge verdict="insufficient_data" />
        <VerdictBadge verdict="pending" />
      </>
    );
    expect(screen.getByText("Improved")).toBeInTheDocument();
    expect(screen.getByText("Unchanged")).toBeInTheDocument();
    expect(screen.getByText("Regressed")).toBeInTheDocument();
    expect(screen.getByText("Insufficient data")).toBeInTheDocument();
    expect(screen.getByText("Evaluating")).toBeInTheDocument();
  });
});
