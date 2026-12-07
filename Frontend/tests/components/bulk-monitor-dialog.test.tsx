import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { BulkMonitorDialog } from "@/components/forms/bulk-monitor-dialog";
import * as activeOrgHook from "@/hooks/use-active-org";
import * as monitorQueries from "@/lib/api/queries/monitors";

describe("BulkMonitorDialog", () => {
  it("scans pages, marks existing monitors, and submits bulk creation", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    vi.spyOn(activeOrgHook, "useActiveOrg").mockReturnValue({
      org: {
        id: "11111111-1111-1111-1111-111111111111",
        name: "Acme Dev",
        slug: "acme",
        is_personal: false,
        plan_tier: "free",
        role: "owner",
        created_at: "2026-12-06T00:00:00Z",
      },
      orgSlug: "acme",
      isLoading: false,
      error: null,
    });

    const discoverSpy = vi
      .spyOn(monitorQueries, "discoverMonitorPages")
      .mockResolvedValue({
        base_url: "https://shop.example.com/",
        source_summary: "Discovered 2 page(s) from HTML links.",
        candidates: [
          {
            name: "Home",
            url: "https://shop.example.com/",
            path: "/",
            source: "seed",
            already_monitored: true,
          },
          {
            name: "Menu",
            url: "https://shop.example.com/menu",
            path: "/menu",
            source: "html",
            already_monitored: false,
          },
        ],
      });

    const bulkSpy = vi
      .spyOn(monitorQueries, "bulkCreateMonitors")
      .mockResolvedValue({
        created: [],
        skipped_urls: [],
      });

    const onOpenChange = vi.fn();

    render(
      <QueryClientProvider client={qc}>
        <BulkMonitorDialog
          projectId="22222222-2222-2222-2222-222222222222"
          defaultUrl="https://shop.example.com"
          open
          onOpenChange={onOpenChange}
        />
      </QueryClientProvider>
    );

    fireEvent.click(screen.getByRole("button", { name: /Scan pages/i }));

    await waitFor(() => {
      expect(discoverSpy).toHaveBeenCalledWith("22222222-2222-2222-2222-222222222222", {
        url: "https://shop.example.com",
        max_pages: 25,
      });
    });

    await waitFor(() => {
      expect(screen.getByText("Already monitored")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: /Create 1 monitor/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Create 1 monitor/i }));

    await waitFor(() => {
      expect(bulkSpy).toHaveBeenCalledWith(
        "22222222-2222-2222-2222-222222222222",
        expect.objectContaining({
          items: [{ name: "Menu", url: "https://shop.example.com/menu" }],
        })
      );
      expect(onOpenChange).toHaveBeenCalledWith(false);
    });
  });
});
