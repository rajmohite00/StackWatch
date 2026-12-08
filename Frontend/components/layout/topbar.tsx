"use client";

import Link from "next/link";
import { Menu, RefreshCw } from "lucide-react";
import { ThemeToggle } from "@/components/layout/theme-toggle";
import { UserMenu } from "@/components/layout/user-menu";
import { Button } from "@/components/ui/button";
import type { UserRead } from "@/lib/api/queries/auth";
import { cn } from "@/lib/utils";

export type TopbarProps = {
  orgName: string;
  orgSlug: string;
  user: UserRead | null;
  onOpenMobileMenu: () => void;
  onRefresh: () => void;
  refreshing?: boolean;
};

export function Topbar({
  orgName,
  orgSlug,
  user,
  onOpenMobileMenu,
  onRefresh,
  refreshing = false,
}: TopbarProps) {
  return (
    <header className="flex h-14 shrink-0 items-center justify-between gap-4 border-b border-border bg-surface/95 px-4 backdrop-blur-sm lg:px-6">
      <div className="flex min-w-0 items-center gap-3">
        <Button
          type="button"
          variant="ghost"
          size="icon"
          aria-label="Open menu"
          className="shrink-0 lg:hidden"
          onClick={onOpenMobileMenu}
        >
          <Menu className="h-5 w-5" />
        </Button>

        {/* StackWatch logo — visible on mobile where sidebar is hidden */}
        <div className="flex items-center gap-2 lg:hidden">
          <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-accent">
            <span className="text-xs font-bold text-white">SW</span>
          </div>
        </div>

        <nav aria-label="Breadcrumb" className="hidden min-w-0 items-center gap-1.5 text-sm sm:flex">
          <Link
            href={`/o/${orgSlug}`}
            className="truncate font-semibold text-text hover:text-accent transition-colors"
          >
            {orgName}
          </Link>
        </nav>
      </div>

      <div className="flex items-center gap-2">
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={refreshing}
          onClick={onRefresh}
          aria-label="Refresh workspace data"
          className="gap-1.5"
        >
          <RefreshCw className={cn("h-3.5 w-3.5", refreshing && "animate-spin")} />
          <span className="hidden sm:inline">{refreshing ? "Refreshing…" : "Refresh"}</span>
        </Button>
        <ThemeToggle />
        <UserMenu user={user} />
      </div>
    </header>
  );
}
