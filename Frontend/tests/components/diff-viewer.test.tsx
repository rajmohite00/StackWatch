import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DiffViewer } from "@/components/code/diff-viewer";

const SAMPLE_FILES = [
  {
    path: "src/checkout.py",
    original_content_sha: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    additions: 1,
    deletions: 1,
    hunks: [
      {
        old_start: 1,
        old_lines: 4,
        new_start: 1,
        new_lines: 4,
        lines: [
          { type: "context" as const, old_no: 1, new_no: 1, text: "def pay(timeout_ms=200):" },
          { type: "del" as const, old_no: 2, new_no: null, text: "    limit = 200" },
          { type: "add" as const, old_no: null, new_no: 2, text: "    limit = 2000" },
          { type: "context" as const, old_no: 3, new_no: 3, text: "    return limit" },
        ],
      },
    ],
  },
  {
    path: "src/retry.py",
    original_content_sha: "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
    additions: 1,
    deletions: 0,
    hunks: [
      {
        old_start: 1,
        old_lines: 2,
        new_start: 1,
        new_lines: 3,
        lines: [
          { type: "context" as const, old_no: 1, new_no: 1, text: "RETRIES = 1" },
          { type: "add" as const, old_no: null, new_no: 2, text: "BACKOFF = 2" },
        ],
      },
    ],
  },
];

describe("DiffViewer", () => {
  it("renders file tabs, switches files, and toggles between unified and split modes", () => {
    render(<DiffViewer files={SAMPLE_FILES} />);

    expect(screen.getAllByText("src/checkout.py").length).toBeGreaterThan(0);
    expect(screen.getAllByText(/limit = 2000/).length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: "Split" }));
    expect(screen.getAllByText(/limit = 200/).length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("tab", { name: /src\/retry\.py/i }));
    expect(screen.getAllByText("BACKOFF = 2").length).toBeGreaterThan(0);
  });
});
