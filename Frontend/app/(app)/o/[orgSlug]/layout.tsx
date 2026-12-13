"use client";

import { useParams, usePathname } from "next/navigation";
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Sidebar } from "@/components/layout/sidebar";
import { Topbar } from "@/components/layout/topbar";
import { Sheet, SheetContent } from "@/components/ui/sheet";
import { useActiveOrg } from "@/hooks/use-active-org";
import { useCurrentUser } from "@/hooks/use-current-user";
import { cn } from "@/lib/utils";

export default function OrgWorkspaceLayout({ children }: { children: React.ReactNode }) {
  const params = useParams<{ orgSlug: string }>();
  const pathname = usePathname();
  const queryClient = useQueryClient();
  const { user, organizations } = useCurrentUser();
  const { org } = useActiveOrg();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  async function handleRefresh() {
    if (refreshing) return;
    setRefreshing(true);
    try {
      await queryClient.invalidateQueries({ refetchType: "active" });
      toast.success("Workspace data refreshed.");
    } catch {
      toast.error("Unable to refresh workspace data.");
    } finally {
      setRefreshing(false);
    }
  }

  return (
    <div className="flex min-h-screen bg-background">
      {/* Desktop sidebar */}
      <aside
        className={cn(
          "hidden shrink-0 border-r border-border bg-sidebar-bg transition-all duration-200 ease-in-out lg:block",
          collapsed ? "w-[60px]" : "w-[232px]"
        )}
      >
        <div className="sticky top-0 h-screen overflow-y-auto">
          <Sidebar
            orgSlug={params.orgSlug}
            role={org?.role}
            organizations={organizations}
            collapsed={collapsed}
            onToggleCollapse={() => setCollapsed((prev) => !prev)}
          />
        </div>
      </aside>

      {/* Mobile drawer */}
      <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
        <SheetContent className="w-[232px] p-0">
          <Sidebar
            orgSlug={params.orgSlug}
            role={org?.role}
            organizations={organizations}
            onNavigate={() => setMobileOpen(false)}
          />
        </SheetContent>
      </Sheet>

      {/* Main content area */}
      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar
          orgName={org?.name ?? params.orgSlug}
          orgSlug={params.orgSlug}
          user={user}
          onOpenMobileMenu={() => setMobileOpen(true)}
          onRefresh={() => void handleRefresh()}
          refreshing={refreshing}
        />
        <main className="mx-auto w-full max-w-[1440px] flex-1 p-4 md:p-5 lg:p-6">
          <div key={pathname} className="sw-page-enter">
            {children}
          </div>
        </main>
      </div>
    </div>
  );
}
