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
    <header className="flex h-14 shrink-0 items-center justify-between gap-4 border-b border-border bg-surface px-4 lg:px-6">
      <div className="flex min-w-0 items-center gap-3">
        <Button
          type="button"
          variant="ghost"
          size="icon"
          aria-label="Open menu"
          className="lg:hidden"
          onClick={onOpenMobileMenu}
        >
          <Menu className="h-5 w-5" />
        </Button>
        <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1.5 text-sm">
          <Link href={`/o/${orgSlug}`} className="truncate font-medium text-text hover:underline">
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
