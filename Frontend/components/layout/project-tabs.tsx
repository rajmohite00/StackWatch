"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";

export type ProjectTabsProps = {
  orgSlug: string;
  projectId: string;
};

export function ProjectTabs({ orgSlug, projectId }: ProjectTabsProps) {
  const pathname = usePathname();
  const base = `/o/${orgSlug}/projects/${projectId}`;

  const tabs = [
    { href: base, label: "Overview", exact: true },
    { href: `${base}/monitors`, label: "Monitors", exact: false },
    { href: `${base}/flows`, label: "User Flows", exact: false },
    { href: `${base}/deployments`, label: "Deployments", exact: false },
    { href: `${base}/settings`, label: "Settings", exact: false },
  ];

  return (
    <nav
      aria-label="Project navigation"
      className="flex gap-1 overflow-x-auto border-b border-border"
    >
      {tabs.map((tab) => {
        const active = tab.exact
          ? pathname === tab.href
          : pathname === tab.href || pathname.startsWith(`${tab.href}/`);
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
