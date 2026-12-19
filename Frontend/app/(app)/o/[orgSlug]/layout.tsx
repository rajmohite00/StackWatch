"use client";

import { useParams, usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Sidebar } from "@/components/layout/sidebar";
import { Topbar } from "@/components/layout/topbar";
import { Sheet, SheetContent } from "@/components/ui/sheet";
import { useActiveOrg } from "@/hooks/use-active-org";
import { useCurrentUser } from "@/hooks/use-current-user";
import { cn } from "@/lib/utils";

const SIDEBAR_KEY = "stackwatch-sidebar-collapsed";

export default function OrgWorkspaceLayout({ children }: { children: React.ReactNode }) {
  const params = useParams<{ orgSlug: string }>();
  const pathname = usePathname();
  const queryClient = useQueryClient();
  const { user, organizations } = useCurrentUser();
  const { org } = useActiveOrg();
  const [collapsed, setCollapsed] = useState(false);

  // Remember the sidebar width choice between visits.
  useEffect(() => {
    try {
      setCollapsed(window.localStorage.getItem(SIDEBAR_KEY) === "1");
    } catch {
      // Storage can be unavailable in private modes.
    }
  }, []);

  // Ctrl+B / Cmd+B toggles the sidebar, except while typing in a field.
  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "b") return;
      const target = event.target as HTMLElement | null;
      if (
        target &&
        (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName))
      ) {
        return;
      }
      event.preventDefault();
      toggleCollapsed();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  function toggleCollapsed() {
    setCollapsed((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem(SIDEBAR_KEY, next ? "1" : "0");
      } catch {
        // Ignore storage errors.
      }
      return next;
    });
  }
  const [mobileOpen, setMobileOpen] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  async function handleRefresh() {
    if (refreshing) return;
    setRefreshing(true);
    try {
      await queryClient.invalidateQueries({ refetchType: "active" });
      toast.success("Workspace data refreshed");
    } catch {
      toast.error("Unable to refresh workspace data");
    } finally {
      setRefreshing(false);
    }
  }

  return (
    <div className="flex min-h-screen bg-background">
      {/* Desktop sidebar */}
      <aside
        className={cn(
          "hidden shrink-0 border-r border-border bg-sidebar-bg lg:block",
          collapsed ? "w-16" : "w-[248px]"
        )}
      >
        <div className="sticky top-0 h-screen overflow-y-auto">
          <Sidebar
            orgSlug={params.orgSlug}
            role={org?.role}
            organizations={organizations}
            collapsed={collapsed}
            onToggleCollapse={toggleCollapsed}
          />
        </div>
      </aside>

      {/* Mobile drawer */}
      <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
        <SheetContent className="w-[264px] p-0">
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
        <main className="mx-auto w-full max-w-[1440px] flex-1 px-4 py-6 md:px-6 lg:px-8 lg:py-8">
          <div key={pathname} className="sw-page-enter">
            {children}
          </div>
        </main>
      </div>
    </div>
  );
}
