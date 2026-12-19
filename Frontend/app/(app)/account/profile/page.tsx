"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Monitor, Moon, Shield, Sun, UserCheck } from "lucide-react";
import { toast } from "sonner";
import { useTheme, type ThemeMode } from "@/components/layout/theme-provider";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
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
      toast.success("Profile updated");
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
      toast.success("Account deleted");
      router.push("/login");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to delete account.");
    } finally {
      setDeleting(false);
    }
  }

  const backHref = organizations[0] ? `/o/${organizations[0].slug}` : "/onboarding";
  const initials =
    (user?.full_name || user?.email || "U")
      .split(/\s+/)
      .slice(0, 2)
      .map((part) => part[0]?.toUpperCase() ?? "")
      .join("") || "U";

  const themeOptions: { mode: ThemeMode; label: string; icon: typeof Sun }[] = [
    { mode: "light", label: "Light", icon: Sun },
    { mode: "dark", label: "Dark", icon: Moon },
    { mode: "system", label: "System", icon: Monitor },
  ];

  return (
    <div className="min-h-screen bg-background">
      <div className="mx-auto max-w-4xl space-y-6 px-4 py-6 sm:px-6 sm:py-8">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-medium tracking-[-0.015em] text-text">Profile</h1>
            <p className="text-sm text-muted">Manage your personal account details &amp; appearance.</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button asChild variant="outline" size="sm">
              <Link href="/account/security">
                <Shield className="h-4 w-4" />
                <span>Security</span>
              </Link>
            </Button>
            <Button asChild variant="outline" size="sm">
              <Link href={backHref}>
                <ArrowLeft className="h-4 w-4" />
                <span>Back to workspace</span>
              </Link>
            </Button>
          </div>
        </div>

        {/* Profile Summary Banner */}
        <Card>
          <CardContent className="flex flex-col items-start justify-between gap-4 p-5 sm:flex-row sm:items-center">
            <div className="flex items-center gap-4">
              <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-full bg-surface-raised text-lg font-medium text-muted ring-1 ring-border">
                {initials}
              </div>
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="truncate text-base font-semibold text-text">
                    {user?.full_name || "StackWatch User"}
                  </h2>
                  <span className="inline-flex items-center gap-1 rounded-full bg-status-up-soft px-2.5 py-0.5 text-xs font-medium text-status-up">
                    <UserCheck className="h-3 w-3" />
                    <span>Active</span>
                  </span>
                </div>
                <p className="truncate text-sm text-muted">{user?.email ?? ""}</p>
              </div>
            </div>
            <div className="rounded-lg border border-border bg-surface-raised px-3 py-1.5 text-xs font-medium text-muted">
              {organizations.length} {organizations.length === 1 ? "Workspace" : "Workspaces"}
            </div>
          </CardContent>
        </Card>

        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <Card className="lg:col-span-2">
            <CardHeader>
              <CardTitle>Account details</CardTitle>
              <CardDescription>Update your display name across StackWatch.</CardDescription>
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
                  {saving && <Spinner />}
                  {saving ? "Saving…" : "Save changes"}
                </Button>
              </form>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Appearance</CardTitle>
              <CardDescription>
                Choose how StackWatch renders on this browser.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="grid grid-cols-3 gap-2 lg:grid-cols-1" role="group" aria-label="Theme preference">
                {themeOptions.map(({ mode, label, icon: Icon }) => {
                  const active = theme === mode;
                  return (
                    <button
                      key={mode}
                      type="button"
                      onClick={() => setTheme(mode)}
                      className={`flex items-center justify-center gap-2 rounded-lg border px-3 py-2.5 text-sm font-medium transition-colors duration-150 lg:justify-start ${
                        active
                          ? "border-accent bg-accent-soft text-accent shadow-sm"
                          : "border-border bg-surface-raised text-muted hover:border-border-strong hover:text-text"
                      }`}
                    >
                      <Icon className="h-4 w-4 shrink-0" />
                      <span>{label}</span>
                    </button>
                  );
                })}
              </div>
            </CardContent>
          </Card>
        </div>

        <Card className="border-status-down/30">
          <CardHeader>
            <CardTitle className="text-status-down">Delete account</CardTitle>
            <CardDescription>
              Transfer ownership of any multi-member organizations before deleting your account.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={(e) => void handleDelete(e)} className="flex flex-col gap-3 sm:flex-row sm:items-end">
              <div className="flex-1 space-y-1.5">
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
                {deleting && <Spinner />}
                {deleting ? "Deleting…" : "Delete account"}
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
