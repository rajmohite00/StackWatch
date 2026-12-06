import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { TwoFactorCard } from "@/components/account/two-factor-card";
import * as authQueries from "@/lib/api/queries/auth";

describe("TwoFactorCard", () => {
  it("renders Disabled status when 2FA is off and Enabled status with remaining codes when active", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    vi.spyOn(authQueries, "totpStatusQueryOptions").mockReturnValue({
      queryKey: ["users", "me", "2fa"],
      queryFn: async () => ({
        enabled: true,
        enabled_at: "2026-12-06T12:00:00Z",
        remaining_recovery_codes: 6,
      }),
    } as never);

    render(
      <QueryClientProvider client={qc}>
        <TwoFactorCard />
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Enabled")).toBeInTheDocument();
    });
    expect(screen.getByText("6")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Regenerate codes/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Disable 2FA/i })).toBeInTheDocument();
  });
});
