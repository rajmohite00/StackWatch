"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { useTheme, type ThemeMode } from "@/components/layout/theme-provider";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useCurrentUser } from "@/hooks/use-current-user";
import { ApiError } from "@/lib/api/errors";
import { authKeys, deleteAccount, updateProfile } from "@/lib/api/queries/auth";

export default function ProfilePage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { user, organizations } = useCurrentUser();
  const { theme, setTheme } = useTheme();
  const [fullName, setFullName] = useState("");
  const [saving, setSaving] = useState(false);
  const [deletePassword, setDeletePassword] = useState("");
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    if (user) setFullName(user.full_name);
  }, [user]);

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      await updateProfile(fullName);
      await queryClient.invalidateQueries({ queryKey: authKeys.me });
      toast.success("Profile updated.");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to update profile.");
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(e: React.FormEvent) {
    e.preventDefault();
    setDeleting(true);
    try {
      await deleteAccount(deletePassword);
      queryClient.clear();
      toast.success("Account deleted.");
      router.push("/login");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to delete account.");
    } finally {
      setDeleting(false);
    }
  }

  const backHref = organizations[0] ? `/o/${organizations[0].slug}` : "/onboarding";

  return (
    <div className="mx-auto max-w-2xl space-y-6 p-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold text-text">Profile</h1>
          <p className="text-sm text-muted">Manage your personal account details.</p>
        </div>
        <div className="flex gap-2">
          <Button asChild variant="outline" size="sm">
            <Link href="/account/security">Security</Link>
          </Button>
          <Button asChild variant="outline" size="sm">
            <Link href={backHref}>Back to workspace</Link>
          </Button>
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Account details</CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={(e) => void handleSave(e)} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="profile-email">Email</Label>
              <Input id="profile-email" value={user?.email ?? ""} disabled />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="profile-name">Full name</Label>
              <Input
                id="profile-name"
                required
                maxLength={120}
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
              />
            </div>
            <Button type="submit" disabled={saving}>
              {saving ? "Saving…" : "Save changes"}
            </Button>
          </form>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Appearance</CardTitle>
          <CardDescription>
            Choose how StackWatch renders across the dashboard on this browser.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="flex flex-wrap gap-2" role="group" aria-label="Theme preference">
            {(["light", "dark", "system"] as ThemeMode[]).map((mode) => (
              <Button
                key={mode}
                type="button"
                variant={theme === mode ? "default" : "outline"}
                size="sm"
                className="capitalize"
                onClick={() => setTheme(mode)}
              >
                {mode}
              </Button>
            ))}
          </div>
        </CardContent>
      </Card>

      <Card className="border-status-down/30">
        <CardHeader>
          <CardTitle className="text-status-down">Delete account</CardTitle>
          <CardDescription>
            Transfer ownership of any multi-member organizations before deleting your account.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={(e) => void handleDelete(e)} className="space-y-3">
            <div className="space-y-1.5">
              <Label htmlFor="delete-pw">Confirm with password</Label>
              <Input
                id="delete-pw"
                type="password"
                required
                value={deletePassword}
                onChange={(e) => setDeletePassword(e.target.value)}
              />
            </div>
            <Button type="submit" variant="destructive" disabled={deleting}>
              {deleting ? "Deleting…" : "Delete account"}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
