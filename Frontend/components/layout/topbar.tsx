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
    <header className="sticky top-0 z-30 flex h-14 shrink-0 items-center justify-between gap-2 border-b border-border bg-surface/95 px-3 backdrop-blur-md sm:gap-4 sm:px-4 lg:px-6">
      <div className="flex min-w-0 flex-1 items-center gap-2 sm:gap-3">
        <Button
          type="button"
          variant="ghost"
          size="icon"
          aria-label="Open menu"
          className="h-10 w-10 shrink-0 lg:hidden"
          onClick={onOpenMobileMenu}
        >
          <Menu className="h-5 w-5" />
        </Button>

        {/* StackWatch logo — visible on mobile where sidebar is hidden */}
        <Link href={`/o/${orgSlug}`} className="flex min-w-0 items-center gap-2 lg:hidden">
          <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-accent shadow-sm">
            <span className="text-xs font-bold text-white">SW</span>
          </div>
          <span className="truncate text-sm font-semibold text-text sm:hidden">
            {orgName}
          </span>
        </Link>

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
