"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { BookOpen, LogOut, Shield, User } from "lucide-react";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { logout, type UserRead } from "@/lib/api/queries/auth";
import { cn } from "@/lib/utils";

export type UserMenuProps = {
  user: UserRead | null;
  compact?: boolean;
};

function initials(name?: string | null, email?: string | null): string {
  const source = (name || email || "U").trim();
  const parts = source.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  return source.slice(0, 1).toUpperCase();
}

export function UserMenu({ user, compact = false }: UserMenuProps) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [signingOut, setSigningOut] = useState(false);

  async function handleLogout() {
    if (signingOut) return;
    setSigningOut(true);
    try {
      await logout();
    } finally {
      queryClient.clear();
      router.push("/login");
    }
  }

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          aria-label="Account menu"
          className={cn(
            "flex h-8 items-center gap-2 rounded-lg border border-transparent pl-1 text-left text-[13px] text-text",
            "transition-[background-color,border-color] duration-150 hover:border-border hover:bg-surface data-[state=open]:border-border data-[state=open]:bg-surface",
            compact ? "pr-1" : "pr-2.5"
          )}
        >
          <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-surface-raised text-[11px] font-medium text-muted ring-1 ring-border">
            {initials(user?.full_name, user?.email)}
          </span>
          {!compact && (
            <span className="hidden max-w-[140px] truncate font-medium sm:inline">
              {user?.full_name ?? "Account"}
            </span>
          )}
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-60">
        <div className="px-2 py-2">
          <p className="truncate text-sm font-medium text-text">{user?.full_name}</p>
          <p className="truncate text-xs text-subtle">{user?.email}</p>
        </div>
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={() => router.push("/account/profile")}>
          <User />
          <span>Profile</span>
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={() => router.push("/account/security")}>
          <Shield />
          <span>Security</span>
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={() => router.push("/docs")}>
          <BookOpen />
          <span>Docs</span>
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem disabled={signingOut} onSelect={() => void handleLogout()}>
          <LogOut />
          <span>{signingOut ? "Signing out…" : "Sign out"}</span>
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
