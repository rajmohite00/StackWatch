"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  AlertTriangle,
  BookOpen,
  ChevronLeft,
  ChevronRight,
  FileBarChart,
  FolderGit2,
  GitBranch,
  Settings,
} from "lucide-react";
import { OrgSwitcher } from "@/components/layout/org-switcher";
import { Separator } from "@/components/ui/separator";
import type { OrgWithRoleRead } from "@/lib/api/queries/auth";
import { can, type OrgRole } from "@/lib/permissions";
import { cn } from "@/lib/utils";

export type SidebarProps = {
  orgSlug: string;
  role?: OrgRole | null;
  organizations: OrgWithRoleRead[];
  collapsed?: boolean;
  onToggleCollapse?: () => void;
  onNavigate?: () => void;
};

export function Sidebar({
  orgSlug,
  role,
  organizations,
  collapsed = false,
  onToggleCollapse,
  onNavigate,
}: SidebarProps) {
  const pathname = usePathname();
  const base = `/o/${orgSlug}`;

  const primaryItems = [
    { href: base, label: "Overview", icon: Activity, exact: true },
    { href: `${base}/projects`, label: "Projects", icon: FolderGit2, exact: false },
    { href: `${base}/incidents`, label: "Incidents", icon: AlertTriangle, exact: false },
    { href: `${base}/reports`, label: "Reports", icon: FileBarChart, exact: false },
  ];

  const secondaryItems = [
    {
      href: `${base}/integrations`,
      label: "Integrations",
      icon: GitBranch,
      visible: can(role, "manage_integrations"),
    },
    {
      href: can(role, "manage_members") ? `${base}/settings/general` : `${base}/settings/notifications`,
      label: "Settings",
      icon: Settings,
      visible: can(role, "manage_monitors"),
      matchPrefix: `${base}/settings`,
    },
  ].filter((item) => item.visible);

  return (
    <div className="flex h-full flex-col bg-sidebar-bg">
      {/* Brand + org switcher */}
      <div className="flex items-center justify-between gap-2 px-3 py-3">
        <div className="min-w-0 flex-1">
          <OrgSwitcher organizations={organizations} activeSlug={orgSlug} collapsed={collapsed} />
        </div>
        {onToggleCollapse && (
          <button
            type="button"
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            onClick={onToggleCollapse}
            className="hidden rounded-lg p-1.5 text-muted transition-colors hover:bg-background hover:text-text lg:inline-flex"
          >
            {collapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </button>
        )}
      </div>

      <Separator />

      {/* Primary nav */}
      <nav className="flex-1 space-y-0.5 px-2 py-3" aria-label="Workspace navigation">
        {primaryItems.map((item) => {
          const Icon = item.icon;
          const active = item.exact
            ? pathname === item.href
            : pathname === item.href || pathname.startsWith(`${item.href}/`);
          return (
            <Link
              key={item.href}
              href={item.href}
              onClick={onNavigate}
              title={collapsed ? item.label : undefined}
              className={cn(
                "flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm font-semibold transition-all duration-100 active:scale-[0.98]",
                active
                  ? "bg-sidebar-active-bg text-sidebar-active-text shadow-sm"
                  : "text-muted hover:bg-background hover:text-text hover:shadow-sm"
              )}
            >
              <Icon
                className={cn("h-4.5 w-4.5 shrink-0", active ? "text-sidebar-active-text" : "")}
                strokeWidth={active ? 2.25 : 1.75}
              />
              {!collapsed && <span>{item.label}</span>}
            </Link>
          );
        })}

        {secondaryItems.length > 0 && <div className="py-1"><Separator /></div>}

        {secondaryItems.map((item) => {
          const Icon = item.icon;
          const prefix = item.matchPrefix ?? item.href;
          const active = pathname === item.href || pathname.startsWith(`${prefix}/`);
          return (
            <Link
              key={item.href}
              href={item.href}
              onClick={onNavigate}
              title={collapsed ? item.label : undefined}
              className={cn(
                "flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm font-semibold transition-all duration-100 active:scale-[0.98]",
                active
                  ? "bg-sidebar-active-bg text-sidebar-active-text shadow-sm"
                  : "text-muted hover:bg-background hover:text-text hover:shadow-sm"
              )}
            >
              <Icon
                className={cn("h-4.5 w-4.5 shrink-0", active ? "text-sidebar-active-text" : "")}
                strokeWidth={active ? 2.25 : 1.75}
              />
              {!collapsed && <span>{item.label}</span>}
            </Link>
          );
        })}
      </nav>

      {/* Bottom help link */}
      <div className="border-t border-border p-2">
        <Link
          href="/docs"
          onClick={onNavigate}
          className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm font-semibold text-muted transition-all duration-100 hover:bg-background hover:text-text hover:shadow-sm active:scale-[0.98]"
          title={collapsed ? "Docs & Help" : undefined}
        >
          <BookOpen className="h-4.5 w-4.5 shrink-0" strokeWidth={1.75} />
          {!collapsed && <span>Docs &amp; Help</span>}
        </Link>
      </div>
    </div>
  );
}
