"use client";

import { ListSkeleton } from "@/components/feedback/loading-skeletons";
import Link from "next/link";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ErrorState } from "@/components/feedback/error-state";
import { TwoFactorCard } from "@/components/account/two-factor-card";
import { useCurrentUser } from "@/hooks/use-current-user";
import { ApiError } from "@/lib/api/errors";
import {
  authKeys,
  changePassword,
  revokeSession,
  sessionsQueryOptions,
} from "@/lib/api/queries/auth";
import { formatRelativeTime } from "@/lib/format/time";

export default function SecurityPage() {
  const queryClient = useQueryClient();
  const { organizations } = useCurrentUser();
  const sessionsQuery = useQuery(sessionsQueryOptions());
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [saving, setSaving] = useState(false);

  async function handlePasswordChange(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      await changePassword(currentPassword, newPassword);
      setCurrentPassword("");
      setNewPassword("");
      await queryClient.invalidateQueries({ queryKey: authKeys.sessions });
      toast.success("Password updated. Other sessions have been signed out.");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to update password.");
    } finally {
      setSaving(false);
    }
  }

  async function handleRevoke(sessionId: string) {
    try {
      await revokeSession(sessionId);
      await queryClient.invalidateQueries({ queryKey: authKeys.sessions });
      toast.success("Session revoked");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to revoke session.");
    }
  }

  const backHref = organizations[0] ? `/o/${organizations[0].slug}` : "/onboarding";

  return (
    <div className="mx-auto max-w-2xl space-y-6 p-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-medium tracking-[-0.015em] text-text">Security</h1>
          <p className="text-sm text-muted">Manage your password and active browser sessions.</p>
        </div>
        <div className="flex gap-2">
          <Button asChild variant="outline" size="sm">
            <Link href="/account/profile">Profile</Link>
          </Button>
          <Button asChild variant="outline" size="sm">
            <Link href={backHref}>Back to workspace</Link>
          </Button>
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Change password</CardTitle>
          <CardDescription>Updating your password signs out all other sessions.</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={(e) => void handlePasswordChange(e)} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="current-pw">Current password</Label>
              <Input
                id="current-pw"
                type="password"
                required
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="new-pw">New password (10–128 characters)</Label>
              <Input
                id="new-pw"
                type="password"
                required
                minLength={10}
                maxLength={128}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
              />
            </div>
            <Button type="submit" disabled={saving}>
              {saving && <Spinner />}
              {saving ? "Updating…" : "Update password"}
            </Button>
          </form>
        </CardContent>
      </Card>

      <TwoFactorCard />

      <Card>
        <CardHeader>
          <CardTitle>Active sessions</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {sessionsQuery.isLoading ? (
            <ListSkeleton rows={3} />
          ) : sessionsQuery.error ? (
            <ErrorState error={sessionsQuery.error} onRetry={() => void sessionsQuery.refetch()} />
          ) : (
            (sessionsQuery.data ?? []).map((session) => (
              <div
                key={session.id}
                className="flex items-center justify-between gap-3 rounded-lg border border-border p-3"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="truncate text-sm font-medium text-text">
                      {session.user_agent || "Browser session"}
                    </span>
                    {session.current && <Badge variant="success">Current</Badge>}
                  </div>
                  <p className="text-xs text-muted">
                    {session.ip_address || "Unknown IP"} · Last seen{" "}
                    {formatRelativeTime(session.last_seen_at)}
                  </p>
                </div>
                {!session.current && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => void handleRevoke(session.id)}
                  >
                    Revoke
                  </Button>
                )}
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}
