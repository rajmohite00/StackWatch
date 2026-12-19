"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { TypedConfirmDialog } from "@/components/feedback/typed-confirm-dialog";
import { useActiveOrg } from "@/hooks/use-active-org";
import { ApiError } from "@/lib/api/errors";
import { authKeys } from "@/lib/api/queries/auth";
import { deleteOrganization, updateOrganization } from "@/lib/api/queries/organizations";
import { can } from "@/lib/permissions";

export default function OrgGeneralSettingsPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { org } = useActiveOrg();
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [saving, setSaving] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    if (org) {
      setName(org.name);
      setSlug(org.slug);
    }
  }, [org]);

  if (!org) return null;

  const canEdit = can(org.role, "manage_members");
  const isOwner = can(org.role, "manage_org_owner");

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (!org) return;
    setSaving(true);
    try {
      const updated = await updateOrganization(org.id, { name, slug });
      await queryClient.invalidateQueries({ queryKey: authKeys.me });
      toast.success("Organization updated");
      if (updated.slug !== org.slug) {
        router.replace(`/o/${updated.slug}/settings/general`);
      }
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to update organization.");
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete() {
    if (!org) return;
    setDeleting(true);
    try {
      await deleteOrganization(org.id, org.slug);
      await queryClient.invalidateQueries({ queryKey: authKeys.me });
      toast.success("Organization deletion scheduled");
      setDeleteOpen(false);
      router.push("/account/profile");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to delete organization.");
    } finally {
      setDeleting(false);
    }
  }

  return (
    <div className="max-w-2xl space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-text">General settings</h1>
        <p className="text-sm text-muted">Configure organization name and URL slug.</p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Organization details</CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={(e) => void handleSave(e)} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="org-name">Name</Label>
              <Input
                id="org-name"
                required
                maxLength={80}
                disabled={!canEdit}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="org-slug">Slug</Label>
              <Input
                id="org-slug"
                required
                minLength={3}
                maxLength={48}
                disabled={!canEdit}
                value={slug}
                onChange={(e) => setSlug(e.target.value)}
              />
            </div>
            {canEdit && (
              <Button type="submit" disabled={saving}>
                {saving && <Spinner />}
                {saving ? "Saving…" : "Save changes"}
              </Button>
            )}
          </form>
        </CardContent>
      </Card>

      {isOwner && (
        <Card className="border-status-down/30">
          <CardHeader>
            <CardTitle className="text-status-down">Danger zone</CardTitle>
            <CardDescription>
              Deleting an organization permanently removes its projects, monitors, and history.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Button type="button" variant="destructive" onClick={() => setDeleteOpen(true)}>
              Delete organization
            </Button>
          </CardContent>
        </Card>
      )}

      <TypedConfirmDialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        title="Delete organization"
        description="This action cannot be undone. Type the organization slug to confirm."
        expectedText={org.slug}
        confirmLabel="Delete organization"
        loading={deleting}
        onConfirm={handleDelete}
      />
    </div>
  );
}
