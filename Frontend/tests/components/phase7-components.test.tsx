import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { EvidenceList } from "@/components/incidents/evidence-list";
import { ConfidenceBadge } from "@/components/status/confidence-badge";

describe("Phase 7 AI & Incident Report components", () => {
  it("renders accessible confidence badges", () => {
    render(
      <div>
        <ConfidenceBadge confidence="high" />
        <ConfidenceBadge confidence="medium" />
        <ConfidenceBadge confidence="low" />
      </div>
    );

    expect(screen.getByText("High confidence")).toBeInTheDocument();
    expect(screen.getByText("Medium confidence")).toBeInTheDocument();
    expect(screen.getByText("Low confidence")).toBeInTheDocument();
  });

  it("expands evidence item JSON on click", () => {
    render(
      <EvidenceList
        evidence={[
          {
            id: "ev_1",
            kind: "incident",
            title: "Incident summary",
            data: { status: "open", monitor: "Homepage" },
            source_ref: "incident:1",
          },
        ]}
      />
    );

    const button = screen.getByRole("button", { name: /ev_1/i });
    expect(button).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(button);
    expect(button).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(/"monitor": "Homepage"/)).toBeInTheDocument();
  });
});
