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
            className={cn(
              "whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium transition-colors",
              active
                ? "border-primary text-text"
                : "border-transparent text-muted hover:text-text"
            )}
          >
            {tab.label}
          </Link>
        );
      })}
    </nav>
  );
}
