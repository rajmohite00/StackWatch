import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import OrgOverviewPage from "@/app/(app)/o/[orgSlug]/page";
import * as activeOrgHook from "@/hooks/use-active-org";
import * as projectQueries from "@/lib/api/queries/projects";

describe("OrgOverviewPage empty state (AC-02.1)", () => {
  it("shows empty state with Create project action when organization has no projects", async () => {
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

    vi.spyOn(projectQueries, "orgOverviewQueryOptions").mockReturnValue({
      queryKey: ["org", "11111111-1111-1111-1111-111111111111", "overview"],
      queryFn: async () => ({
        projects: [],
        open_incidents: [],
        recent_deployments: [],
        ssl_expiring: [],
        kpis: {
          projects_total: 0,
          projects_operational: 0,
          open_incidents: 0,
          avg_response_ms_24h: null,
          ssl_expiring_count: 0,
        },
      }),
    } as never);

    render(
      <QueryClientProvider client={qc}>
        <OrgOverviewPage />
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("No projects yet")).toBeInTheDocument();
    });
    const links = screen.getAllByRole("link", { name: /Create project/i });
    expect(links.length).toBeGreaterThanOrEqual(1);
    expect(links[0]).toHaveAttribute("href", "/o/acme/projects/new");
  });
});
