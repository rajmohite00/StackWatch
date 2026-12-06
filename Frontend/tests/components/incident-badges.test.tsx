import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { IncidentStatusBadge } from "@/components/status/incident-status-badge";
import { SeverityBadge } from "@/components/status/severity-badge";

describe("Incident badges", () => {
  it("renders expected severity labels", () => {
    render(
      <>
        <SeverityBadge severity="critical" />
        <SeverityBadge severity="major" />
        <SeverityBadge severity="minor" />
      </>
    );
    expect(screen.getByText("Critical")).toBeInTheDocument();
    expect(screen.getByText("Major")).toBeInTheDocument();
    expect(screen.getByText("Minor")).toBeInTheDocument();
  });

  it("renders expected incident status labels", () => {
    render(
      <>
        <IncidentStatusBadge status="open" />
        <IncidentStatusBadge status="acknowledged" />
        <IncidentStatusBadge status="resolved" />
      </>
    );
    expect(screen.getByText("Open")).toBeInTheDocument();
    expect(screen.getByText("Acknowledged")).toBeInTheDocument();
    expect(screen.getByText("Resolved")).toBeInTheDocument();
  });
});
