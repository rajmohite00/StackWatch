import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { SafeMarkdown } from "@/components/incidents/safe-markdown";

describe("SafeMarkdown", () => {
  it("renders inline code and lists while preventing raw HTML injection", () => {
    const { container } = render(
      <SafeMarkdown
        content={"Upstream `GET /health` failed.\n\n- Check database pool\n- Verify Redis"}
      />
    );

    expect(screen.getByText("GET /health").tagName).toBe("CODE");
    expect(screen.getByText("Check database pool")).toBeInTheDocument();
    expect(screen.getByText("Verify Redis")).toBeInTheDocument();
    expect(container.querySelector("script")).toBeNull();
  });

  it("renders ordered lists as plain escaped text", () => {
    render(<SafeMarkdown content={"1. Inspect deploy\n2. Check <b>logs</b>"} />);

    expect(screen.getByText("Inspect deploy")).toBeInTheDocument();
    expect(screen.getByText("Check <b>logs</b>")).toBeInTheDocument();
  });
});
