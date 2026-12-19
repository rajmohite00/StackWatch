"use client";

import Link from "next/link";
import { Menu, RefreshCw } from "lucide-react";
import { BrandMark } from "@/components/layout/brand";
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
    <header className="sticky top-0 z-30 flex h-14 shrink-0 items-center justify-between gap-2 border-b border-border bg-background/85 px-3 backdrop-blur-md supports-[backdrop-filter]:bg-background/70 sm:gap-4 sm:px-4 lg:px-8">
      <div className="flex min-w-0 flex-1 items-center gap-2 sm:gap-3">
        <Button
          type="button"
          variant="ghost"
          size="icon"
          aria-label="Open menu"
          className="h-9 w-9 shrink-0 lg:hidden"
          onClick={onOpenMobileMenu}
        >
          <Menu className="h-[18px] w-[18px]" strokeWidth={1.5} />
        </Button>

        {/* Mark on small screens, where the sidebar is hidden */}
        <Link href={`/o/${orgSlug}`} className="flex min-w-0 items-center gap-2 lg:hidden">
          <BrandMark />
          <span className="truncate text-sm font-medium text-text sm:hidden">{orgName}</span>
        </Link>

        <nav aria-label="Breadcrumb" className="hidden min-w-0 items-center gap-2 text-sm sm:flex">
          <span className="text-subtle lg:hidden" aria-hidden="true">
            /
          </span>
          <Link
            href={`/o/${orgSlug}`}
            className="truncate font-medium text-text transition-colors duration-150 hover:text-muted"
          >
            {orgName}
          </Link>
        </nav>
      </div>

      <div className="flex items-center gap-1.5 sm:gap-2">
        <Button
          type="button"
          variant="ghost"
          size="sm"
          disabled={refreshing}
          onClick={onRefresh}
          aria-label="Refresh workspace data"
          className="gap-1.5 text-muted"
        >
          <RefreshCw
            className={cn("h-3.5 w-3.5", refreshing && "animate-spin")}
            strokeWidth={1.75}
          />
          <span className="hidden sm:inline">{refreshing ? "Refreshing…" : "Refresh"}</span>
        </Button>
        <ThemeToggle />
        <UserMenu user={user} />
      </div>
    </header>
  );
}
