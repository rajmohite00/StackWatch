"use client";

import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { useIsFetching, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Sidebar } from "@/components/layout/sidebar";
import { Topbar } from "@/components/layout/topbar";
import { Sheet, SheetContent } from "@/components/ui/sheet";
import { useActiveOrg } from "@/hooks/use-active-org";
import { useCurrentUser } from "@/hooks/use-current-user";
import { cn } from "@/lib/utils";

export default function OrgWorkspaceLayout({ children }: { children: React.ReactNode }) {
  const params = useParams<{ orgSlug: string }>();
  const router = useRouter();
  const queryClient = useQueryClient();
  const isFetching = useIsFetching();
  const { user, organizations } = useCurrentUser();
  const { org } = useActiveOrg();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  async function handleRefresh() {
    if (refreshing) return;
    setRefreshing(true);
    try {
      await queryClient.invalidateQueries();
      await queryClient.refetchQueries({ type: "active" });
      router.refresh();
      toast.success("Workspace data refreshed.");
    } catch {
      toast.error("Unable to refresh workspace data.");
    } finally {
      setRefreshing(false);
    }
  }

  return (
    <div className="flex min-h-screen bg-background">
      <aside
        className={cn(
          "hidden shrink-0 border-r border-border bg-surface transition-all duration-150 lg:block",
          collapsed ? "w-16" : "w-60"
        )}
      >
        <Sidebar
          orgSlug={params.orgSlug}
          role={org?.role}
          organizations={organizations}
          collapsed={collapsed}
          onToggleCollapse={() => setCollapsed((prev) => !prev)}
        />
      </aside>

      <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
        <SheetContent>
          <Sidebar
            orgSlug={params.orgSlug}
            role={org?.role}
            organizations={organizations}
            onNavigate={() => setMobileOpen(false)}
          />
        </SheetContent>
      </Sheet>

      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar
          orgName={org?.name ?? params.orgSlug}
          orgSlug={params.orgSlug}
          user={user}
          onOpenMobileMenu={() => setMobileOpen(true)}
          onRefresh={() => void handleRefresh()}
          refreshing={refreshing || isFetching > 0}
        />
        <main className="mx-auto w-full max-w-[1440px] flex-1 p-4 lg:p-6">{children}</main>
      </div>
    </div>
  );
}
