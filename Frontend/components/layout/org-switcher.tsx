"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Check, ChevronsUpDown, Plus } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError } from "@/lib/api/errors";
import { authKeys, type OrgWithRoleRead } from "@/lib/api/queries/auth";
import { createOrganization } from "@/lib/api/queries/organizations";
import { cn } from "@/lib/utils";

export type OrgSwitcherProps = {
  organizations: OrgWithRoleRead[];
  activeSlug: string;
  collapsed?: boolean;
};

export function OrgSwitcher({ organizations, activeSlug, collapsed = false }: OrgSwitcherProps) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [createOpen, setCreateOpen] = useState(false);
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [creating, setCreating] = useState(false);

  const active = organizations.find((o) => o.slug === activeSlug) ?? organizations[0];

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setCreating(true);
    try {
      const created = await createOrganization(name, slug);
      await queryClient.invalidateQueries({ queryKey: authKeys.me });
      setCreateOpen(false);
      setName("");
      setSlug("");
      toast.success(`Created ${created.name}`);
      router.push(`/o/${created.slug}`);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to create organization.");
    } finally {
      setCreating(false);
    }
  }

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <button
            type="button"
            className={cn(
              "flex h-9 w-full items-center gap-2 rounded-lg border border-border bg-surface px-2 text-left text-sm text-text shadow-[var(--shadow-card)]",
              "transition-[background-color,border-color] duration-150 hover:border-border-strong hover:bg-surface-raised data-[state=open]:border-border-strong",
              collapsed && "justify-center px-0"
            )}
            aria-label="Switch organization"
            title={collapsed ? (active?.name ?? activeSlug) : undefined}
          >
            <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-md bg-surface-raised font-mono text-[11px] font-medium text-muted ring-1 ring-border">
              {(active?.name?.[0] ?? activeSlug[0] ?? "S").toUpperCase()}
            </span>
            {!collapsed && (
              <>
                <span className="min-w-0 flex-1 truncate font-medium">{active?.name ?? activeSlug}</span>
                <ChevronsUpDown className="h-3.5 w-3.5 shrink-0 text-subtle" strokeWidth={1.5} />
              </>
            )}
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="w-60">
          <p className="px-2 pt-1.5 pb-1 text-xs text-subtle">Organizations</p>
          {organizations.map((org) => (
            <DropdownMenuItem key={org.id} onSelect={() => router.push(`/o/${org.slug}`)}>
              <span className="min-w-0 flex-1 truncate">{org.name}</span>
              {org.slug === activeSlug ? (
                <Check className="text-text" />
              ) : (
                <span className="font-mono text-[11px] text-subtle">{org.role}</span>
              )}
            </DropdownMenuItem>
          ))}
          <DropdownMenuSeparator />
          <DropdownMenuItem onSelect={() => setCreateOpen(true)}>
            <Plus className="h-4 w-4" />
            <span>New organization</span>
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>

      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Create organization</DialogTitle>
            <DialogDescription>Create a shared workspace for another team or client.</DialogDescription>
          </DialogHeader>
          <form onSubmit={(e) => void handleCreate(e)} className="mt-4 space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="new-org-name">Name</Label>
              <Input
                id="new-org-name"
                required
                maxLength={80}
                value={name}
                onChange={(e) => {
                  const val = e.target.value;
                  setName(val);
                  if (!slug) {
                    setSlug(val.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, ""));
                  }
                }}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="new-org-slug">Slug</Label>
              <Input
                id="new-org-slug"
                required
                minLength={3}
                maxLength={48}
                value={slug}
                onChange={(e) => setSlug(e.target.value)}
              />
            </div>
            <div className="flex justify-end gap-2">
              <Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={creating}>
                {creating && <Spinner />}
                {creating ? "Creating…" : "Create"}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}
