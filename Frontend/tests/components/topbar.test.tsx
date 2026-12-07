import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Topbar } from "@/components/layout/topbar";

vi.mock("@/components/layout/theme-toggle", () => ({
  ThemeToggle: () => <button type="button">Theme</button>,
}));

vi.mock("@/components/layout/user-menu", () => ({
  UserMenu: () => <span>UserMenu</span>,
}));

describe("Topbar", () => {
  it("invokes onRefresh on click and shows refreshing state while pending", () => {
    const onRefresh = vi.fn();
    const { rerender } = render(
      <Topbar
        orgName="Acme Dev"
        orgSlug="acme"
        user={null}
        onOpenMobileMenu={vi.fn()}
        onRefresh={onRefresh}
        refreshing={false}
      />
    );

    const btn = screen.getByRole("button", { name: /Refresh workspace data/i });
    expect(btn).toBeEnabled();
    fireEvent.click(btn);
    expect(onRefresh).toHaveBeenCalledTimes(1);

    rerender(
      <Topbar
        orgName="Acme Dev"
        orgSlug="acme"
        user={null}
        onOpenMobileMenu={vi.fn()}
        onRefresh={onRefresh}
        refreshing
      />
    );
    expect(screen.getByRole("button", { name: /Refresh workspace data/i })).toBeDisabled();
    expect(screen.getByText("Refreshing…")).toBeInTheDocument();
  });
});
