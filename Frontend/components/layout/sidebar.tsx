"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  AlertTriangle,
  BookOpen,
  FileBarChart,
  FolderGit2,
  GitBranch,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  type LucideIcon,
} from "lucide-react";
import { BrandMark } from "@/components/layout/brand";
import { OrgSwitcher } from "@/components/layout/org-switcher";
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

type NavItem = {
  href: string;
  label: string;
  icon: LucideIcon;
  active: boolean;
};

function NavLink({
  item,
  collapsed,
  onNavigate,
}: {
  item: NavItem;
  collapsed: boolean;
  onNavigate?: () => void;
}) {
  const Icon = item.icon;
  return (
    <Link
      href={item.href}
      onClick={onNavigate}
      title={collapsed ? item.label : undefined}
      aria-current={item.active ? "page" : undefined}
      className={cn(
        "group flex h-8 items-center gap-2.5 rounded-lg border px-2 text-sm",
        "transition-[background-color,border-color,color,box-shadow] duration-150 ease-[cubic-bezier(0.22,1,0.36,1)]",
        collapsed && "justify-center px-0",
        item.active
          ? "border-border bg-sidebar-active-bg font-medium text-sidebar-active-text shadow-[var(--shadow-card),var(--highlight-top)]"
          : "border-transparent text-muted hover:bg-sidebar-active-bg/60 hover:text-text"
      )}
    >
      <Icon
        className={cn(
          "h-4 w-4 shrink-0 transition-colors duration-150",
          item.active ? "text-text" : "text-subtle group-hover:text-muted"
        )}
        strokeWidth={1.5}
      />
      {!collapsed && <span className="truncate">{item.label}</span>}
    </Link>
  );
}

function SectionLabel({ children, collapsed }: { children: React.ReactNode; collapsed: boolean }) {
  if (collapsed) return <div className="mx-auto my-3 h-px w-6 bg-border" aria-hidden="true" />;
  return <p className="px-2 pt-5 pb-1.5 text-xs text-subtle">{children}</p>;
}

export function Sidebar({
  orgSlug,
  role,
  organizations,
  collapsed = false,
  onToggleCollapse,
  onNavigate,
}: SidebarProps) {
  const pathname = usePathname() ?? "";
  const base = `/o/${orgSlug}`;

  const isActive = (href: string, exact: boolean, prefix?: string) =>
    exact
      ? pathname === href
      : pathname === href || pathname.startsWith(`${prefix ?? href}/`);

  const primaryItems: NavItem[] = [
    { href: base, label: "Overview", icon: Activity, active: isActive(base, true) },
    {
      href: `${base}/projects`,
      label: "Projects",
      icon: FolderGit2,
      active: isActive(`${base}/projects`, false),
    },
    {
      href: `${base}/incidents`,
      label: "Incidents",
      icon: AlertTriangle,
      active: isActive(`${base}/incidents`, false),
    },
    {
      href: `${base}/reports`,
      label: "Reports",
      icon: FileBarChart,
      active: isActive(`${base}/reports`, false),
    },
  ];

  const settingsHref = can(role, "manage_members")
    ? `${base}/settings/general`
    : `${base}/settings/notifications`;

  const secondaryItems: NavItem[] = [
    ...(can(role, "manage_integrations")
      ? [
          {
            href: `${base}/integrations`,
            label: "Integrations",
            icon: GitBranch,
            active: isActive(`${base}/integrations`, false),
          },
        ]
      : []),
    ...(can(role, "manage_monitors")
      ? [
          {
            href: settingsHref,
            label: "Settings",
            icon: Settings,
            active: pathname === settingsHref || pathname.startsWith(`${base}/settings/`),
          },
        ]
      : []),
  ];

  return (
    <div className="flex h-full flex-col bg-sidebar-bg">
      {/* Brand */}
      <div
        className={cn(
          "flex h-14 shrink-0 items-center gap-2 px-4",
          collapsed ? "justify-center px-0" : "justify-between"
        )}
      >
        {collapsed && onToggleCollapse ? (
          // Collapsed: the mark doubles as the expand control, like most desktop apps.
          <button
            type="button"
            aria-label="Expand sidebar"
            title="Expand sidebar (Ctrl+B)"
            onClick={onToggleCollapse}
            className="group relative hidden h-9 w-9 items-center justify-center rounded-lg transition-colors duration-150 hover:bg-sidebar-active-bg lg:inline-flex"
          >
            <BrandMark className="transition-opacity duration-150 group-hover:opacity-0 group-focus-visible:opacity-0" />
            <PanelLeftOpen
              className="absolute h-[18px] w-[18px] text-text opacity-0 transition-opacity duration-150 group-hover:opacity-100 group-focus-visible:opacity-100"
              strokeWidth={1.5}
            />
          </button>
        ) : (
          <Link
            href={base}
            onClick={onNavigate}
            className="flex min-w-0 items-center gap-2 rounded-md"
            aria-label="StackWatch overview"
          >
            <BrandMark />
            {!collapsed && (
              <span className="truncate text-[15px] font-semibold tracking-[-0.01em] text-text">
                StackWatch
              </span>
            )}
          </Link>
        )}
        {onToggleCollapse && !collapsed && (
          <button
            type="button"
            aria-label="Collapse sidebar"
            title="Collapse sidebar (Ctrl+B)"
            onClick={onToggleCollapse}
            className="hidden h-7 w-7 items-center justify-center rounded-md text-subtle transition-colors duration-150 hover:bg-sidebar-active-bg hover:text-text lg:inline-flex"
          >
            <PanelLeftClose className="h-4 w-4" strokeWidth={1.5} />
          </button>
        )}
      </div>

      {/* Organization */}
      <div className={cn("px-3", collapsed && "px-2")}>
        <OrgSwitcher organizations={organizations} activeSlug={orgSlug} collapsed={collapsed} />
      </div>

      {/* Navigation */}
      <nav
        className={cn("flex-1 overflow-y-auto px-3 pb-3", collapsed && "px-2")}
        aria-label="Workspace navigation"
      >
        <SectionLabel collapsed={collapsed}>Workspace</SectionLabel>
        <div className="space-y-0.5">
          {primaryItems.map((item) => (
            <NavLink key={item.href} item={item} collapsed={collapsed} onNavigate={onNavigate} />
          ))}
        </div>

        {secondaryItems.length > 0 && (
          <>
            <SectionLabel collapsed={collapsed}>Manage</SectionLabel>
            <div className="space-y-0.5">
              {secondaryItems.map((item) => (
                <NavLink key={item.href} item={item} collapsed={collapsed} onNavigate={onNavigate} />
              ))}
            </div>
          </>
        )}
      </nav>

      {/* Footer */}
      <div className={cn("space-y-0.5 border-t border-border p-3", collapsed && "p-2")}>
        <NavLink
          item={{ href: "/docs", label: "Docs and help", icon: BookOpen, active: false }}
          collapsed={collapsed}
          onNavigate={onNavigate}
        />
        {onToggleCollapse && collapsed && (
          <button
            type="button"
            aria-label="Expand sidebar from footer"
            title="Expand sidebar (Ctrl+B)"
            onClick={onToggleCollapse}
            className="hidden h-8 w-full items-center justify-center rounded-lg text-subtle transition-colors duration-150 hover:bg-sidebar-active-bg hover:text-text lg:flex"
          >
            <PanelLeftOpen className="h-4 w-4" strokeWidth={1.5} />
          </button>
        )}
      </div>
    </div>
  );
}
