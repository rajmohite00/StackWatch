"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ChevronsUpDown, Plus } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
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
            className="flex w-full items-center justify-between gap-2 rounded-lg border border-border bg-background px-2.5 py-2 text-left text-sm font-medium text-text hover:bg-surface"
            aria-label="Switch organization"
          >
            <span className="truncate">{collapsed ? (active?.name[0] ?? "S") : (active?.name ?? activeSlug)}</span>
            {!collapsed && <ChevronsUpDown className="h-4 w-4 shrink-0 text-muted" />}
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent className="w-56">
          {organizations.map((org) => (
            <DropdownMenuItem key={org.id} onSelect={() => router.push(`/o/${org.slug}`)}>
              <span className="flex-1 truncate">{org.name}</span>
              <span className="text-xs text-muted">{org.role}</span>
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
                {creating ? "Creating…" : "Create"}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}
