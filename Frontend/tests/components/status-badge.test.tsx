import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { StatusBadge } from "@/components/status/status-badge";

describe("StatusBadge", () => {
  it("renders accessible text label alongside status dot for every state", () => {
    render(
      <div>
        <StatusBadge status="up" />
        <StatusBadge status="down" />
        <StatusBadge status="degraded" />
        <StatusBadge status="paused" />
        <StatusBadge status="unknown" />
      </div>
    );

    expect(screen.getByText("Operational")).toBeInTheDocument();
    expect(screen.getByText("Down")).toBeInTheDocument();
    expect(screen.getByText("Degraded")).toBeInTheDocument();
    expect(screen.getByText("Paused")).toBeInTheDocument();
    expect(screen.getByText("No data")).toBeInTheDocument();
  });

  it("AC-02.2 renders Down state in red with explicit text label rather than color alone", () => {
    const { container } = render(<StatusBadge status="down" />);
    const label = within(container).getByText("Down");
    expect(label).toBeInTheDocument();
    expect(container.firstElementChild?.className).toContain("text-status-down");
    expect(container.firstElementChild?.className).toContain("border-status-down/30");
  });
});
