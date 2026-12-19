"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";
import { can, type OrgRole } from "@/lib/permissions";

export function SettingsTabs({ orgSlug, role }: { orgSlug: string; role?: OrgRole | null }) {
  const pathname = usePathname();
  const base = `/o/${orgSlug}/settings`;

  const tabs = [
    { href: `${base}/general`, label: "General", visible: can(role, "manage_members") },
    { href: `${base}/members`, label: "Members", visible: can(role, "manage_members") },
    { href: `${base}/billing`, label: "Billing & plans", visible: can(role, "view_workspace") },
    { href: `${base}/notifications`, label: "Notifications", visible: can(role, "manage_monitors") },
    { href: `${base}/audit-log`, label: "Audit log", visible: can(role, "view_audit_log") },
  ].filter((t) => t.visible);

  return (
    <nav
      aria-label="Organization settings navigation"
      className="flex gap-1 overflow-x-auto border-b border-border"
    >
      {tabs.map((tab) => {
        const active = pathname === tab.href || pathname.startsWith(`${tab.href}/`);
        return (
          <Link
            key={tab.href}
            href={tab.href}
            aria-current={active ? "page" : undefined}
            className={cn(
              "relative -mb-px whitespace-nowrap px-3 py-2.5 text-sm transition-colors duration-150",
              active ? "font-medium text-text" : "text-muted hover:text-text"
            )}
          >
            {tab.label}
            {active && (
              <span className="sw-fade-in absolute inset-x-3 bottom-0 h-0.5 rounded-full bg-text" />
            )}
          </Link>
        );
      })}
    </nav>
  );
}
