"use client";

import Link from "next/link";
import { useParams, usePathname, useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { LogOut, Settings, Shield, Users } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useActiveOrg } from "@/hooks/use-active-org";
import { useCurrentUser } from "@/hooks/use-current-user";
import { logout } from "@/lib/api/queries/auth";
import { can } from "@/lib/permissions";
import { cn } from "@/lib/utils";

export default function OrgWorkspaceLayout({ children }: { children: React.ReactNode }) {
  const params = useParams<{ orgSlug: string }>();
  const pathname = usePathname();
  const router = useRouter();
  const queryClient = useQueryClient();
  const { user, organizations } = useCurrentUser();
  const { org } = useActiveOrg();

  const slug = params.orgSlug;
  const base = `/o/${slug}`;

  const navItems = [
    { href: base, label: "Overview", icon: Shield, visible: true },
    {
      href: `${base}/settings/general`,
      label: "General settings",
      icon: Settings,
      visible: can(org?.role, "manage_members"),
    },
    {
      href: `${base}/settings/members`,
      label: "Members",
      icon: Users,
      visible: can(org?.role, "manage_members"),
    },
  ].filter((item) => item.visible);

  async function handleLogout() {
    await logout();
    queryClient.clear();
    router.push("/login");
  }

  return (
    <div className="flex min-h-screen bg-background">
      <aside className="hidden w-60 shrink-0 border-r border-border bg-surface lg:flex lg:flex-col">
        <div className="border-b border-border p-4">
          <p className="text-xs font-medium text-muted">Workspace</p>
          <select
            aria-label="Switch organization"
            value={slug}
            onChange={(e) => router.push(`/o/${e.target.value}`)}
            className="mt-1 w-full rounded-md border border-border-strong bg-surface px-2.5 py-1.5 text-sm font-medium text-text"
          >
            {organizations.map((item) => (
              <option key={item.id} value={item.slug}>
                {item.name}
              </option>
            ))}
          </select>
        </div>
        <nav className="flex-1 space-y-1 p-3">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={cn(
                  "flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium transition-colors",
                  active ? "bg-background text-text" : "text-muted hover:bg-background hover:text-text"
                )}
              >
                <Icon className="h-4 w-4" />
                <span>{item.label}</span>
              </Link>
            );
          })}
        </nav>
        <div className="border-t border-border p-3 space-y-2">
          <Link
            href="/account/profile"
            className="block truncate rounded-md px-2 py-1 text-xs text-muted hover:text-text"
          >
            {user?.full_name} ({user?.email})
          </Link>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="w-full justify-start"
            onClick={() => void handleLogout()}
          >
            <LogOut className="h-4 w-4" />
            <span>Sign out</span>
          </Button>
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 items-center justify-between border-b border-border bg-surface px-6">
          <span className="text-sm font-medium text-text">{org?.name ?? slug}</span>
          <div className="flex items-center gap-3 text-xs text-muted">
            <Link href="/account/profile" className="hover:text-text">
              Account
            </Link>
            <Link href="/account/security" className="hover:text-text">
              Security
            </Link>
          </div>
        </header>
        <main className="mx-auto w-full max-w-[1440px] flex-1 p-6">{children}</main>
      </div>
    </div>
  );
}
