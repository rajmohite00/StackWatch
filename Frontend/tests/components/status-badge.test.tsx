import { render, screen } from "@testing-library/react";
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
});
