"use client";

import { ListSkeleton } from "@/components/feedback/loading-skeletons";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, KeyRound, ShieldCheck } from "lucide-react";
import { toast } from "sonner";
import { ErrorState } from "@/components/feedback/error-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError } from "@/lib/api/errors";
import {
  authKeys,
  confirmTotp,
  disableTotp,
  regenerateRecoveryCodes,
  setupTotp,
  totpStatusQueryOptions,
} from "@/lib/api/queries/auth";

export function TwoFactorCard() {
  const queryClient = useQueryClient();
  const statusQuery = useQuery(totpStatusQueryOptions());

  const [setupPassword, setSetupPassword] = useState("");
  const [pendingSecret, setPendingSecret] = useState<{ secret: string; otpauth_uri: string } | null>(
    null
  );
  const [confirmCode, setConfirmCode] = useState("");
  const [recoveryCodes, setRecoveryCodes] = useState<string[] | null>(null);
  const [regenPassword, setRegenPassword] = useState("");
  const [disablePassword, setDisablePassword] = useState("");
  const [disableCode, setDisableCode] = useState("");
  const [busy, setBusy] = useState(false);

  async function refreshStatus() {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: authKeys.totpStatus }),
      queryClient.invalidateQueries({ queryKey: authKeys.me }),
      queryClient.invalidateQueries({ queryKey: authKeys.sessions }),
    ]);
  }

  async function handleStartSetup(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const res = await setupTotp(setupPassword);
      setPendingSecret(res);
      setSetupPassword("");
      toast.success("Scan or enter this secret key in your authenticator app");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to start 2FA setup.");
    } finally {
      setBusy(false);
    }
  }

  async function handleConfirmSetup(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const res = await confirmTotp(confirmCode.trim());
      setPendingSecret(null);
      setConfirmCode("");
      setRecoveryCodes(res.recovery_codes);
      await refreshStatus();
      toast.success("Two-factor authentication enabled");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Invalid verification code.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRegenerate(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const res = await regenerateRecoveryCodes(regenPassword);
      setRegenPassword("");
      setRecoveryCodes(res.recovery_codes);
      await refreshStatus();
      toast.success("New recovery codes generated. Previous unused codes are invalidated.");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to regenerate recovery codes.");
    } finally {
      setBusy(false);
    }
  }

  async function handleDisable(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      await disableTotp(disablePassword, disableCode.trim());
      setDisablePassword("");
      setDisableCode("");
      setRecoveryCodes(null);
      await refreshStatus();
      toast.success("Two-factor authentication disabled");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to disable 2FA.");
    } finally {
      setBusy(false);
    }
  }

  async function copyText(text: string, label: string) {
    try {
      await navigator.clipboard.writeText(text);
      toast.success(`${label} copied.`);
    } catch {
      toast.error("Unable to copy to clipboard");
    }
  }

  const data = statusQuery.data;

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-5 w-5 text-accent" />
            <CardTitle>Two-factor authentication (TOTP)</CardTitle>
          </div>
          {data && (
            <Badge variant={data.enabled ? "success" : "secondary"}>
              {data.enabled ? "Enabled" : "Disabled"}
            </Badge>
          )}
        </div>
        <CardDescription>
          Protect your account with a 6-digit authenticator app code and single-use recovery codes.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        {statusQuery.isLoading ? (
          <ListSkeleton rows={2} />
        ) : statusQuery.error ? (
          <ErrorState error={statusQuery.error} onRetry={() => void statusQuery.refetch()} />
        ) : recoveryCodes ? (
          <div className="space-y-3 rounded-lg border border-status-degraded/40 bg-status-degraded/10 p-4">
            <p className="text-sm font-semibold text-text">
              Save your recovery codes now — they are only shown once
            </p>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              {recoveryCodes.map((code) => (
                <code
                  key={code}
                  className="rounded border border-border bg-surface px-2.5 py-1.5 text-center font-mono text-xs text-text"
                >
                  {code}
                </code>
              ))}
            </div>
            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => void copyText(recoveryCodes.join("\n"), "Recovery codes")}
              >
                <Copy className="h-3.5 w-3.5" />
                <span>Copy all</span>
              </Button>
              <Button type="button" size="sm" onClick={() => setRecoveryCodes(null)}>
                I saved these codes
              </Button>
            </div>
          </div>
        ) : data?.enabled ? (
          <div className="space-y-5">
            <p className="text-sm text-muted">
              Remaining unused recovery codes:{" "}
              <strong className="font-mono text-text">{data.remaining_recovery_codes}</strong>
            </p>

            <form
              onSubmit={(e) => void handleRegenerate(e)}
              className="flex flex-col gap-3 rounded-lg border border-border bg-background p-4 sm:flex-row sm:items-end"
            >
              <div className="flex-1 space-y-1.5">
                <Label htmlFor="regen-pw">Password to rotate recovery codes</Label>
                <Input
                  id="regen-pw"
                  type="password"
                  required
                  value={regenPassword}
                  onChange={(e) => setRegenPassword(e.target.value)}
                />
              </div>
              <Button type="submit" variant="outline" disabled={busy}>
                <KeyRound className="h-4 w-4" />
                <span>Regenerate codes</span>
              </Button>
            </form>

            <form
              onSubmit={(e) => void handleDisable(e)}
              className="space-y-3 rounded-lg border border-status-down/30 bg-status-down/5 p-4"
            >
              <p className="text-sm font-medium text-status-down">Disable two-factor authentication</p>
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label htmlFor="disable-pw">Current password</Label>
                  <Input
                    id="disable-pw"
                    type="password"
                    required
                    value={disablePassword}
                    onChange={(e) => setDisablePassword(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="disable-code">6-digit TOTP or recovery code</Label>
                  <Input
                    id="disable-code"
                    type="text"
                    required
                    placeholder="123456"
                    value={disableCode}
                    onChange={(e) => setDisableCode(e.target.value)}
                  />
                </div>
              </div>
              <Button type="submit" variant="destructive" size="sm" disabled={busy}>
                Disable 2FA
              </Button>
            </form>
          </div>
        ) : pendingSecret ? (
          <form onSubmit={(e) => void handleConfirmSetup(e)} className="space-y-4">
            <div className="space-y-2 rounded-lg border border-border bg-background p-4 text-sm">
              <p className="font-medium text-text">Step 1: Add account to your authenticator app</p>
              <p className="text-xs text-muted">
                Enter this Base32 key manually or import the <code>otpauth://</code> URI:
              </p>
              <div className="flex flex-wrap items-center gap-2">
                <code className="rounded border border-border bg-surface px-2.5 py-1 font-mono text-xs text-text">
                  {pendingSecret.secret}
                </code>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => void copyText(pendingSecret.secret, "TOTP secret")}
                >
                  <Copy className="h-3.5 w-3.5" />
                  <span>Copy secret</span>
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => void copyText(pendingSecret.otpauth_uri, "otpauth URI")}
                >
                  Copy URI
                </Button>
              </div>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="totp-confirm-code">Step 2: Enter the 6-digit code to activate</Label>
              <Input
                id="totp-confirm-code"
                type="text"
                required
                inputMode="numeric"
                maxLength={12}
                placeholder="123456"
                value={confirmCode}
                onChange={(e) => setConfirmCode(e.target.value)}
              />
            </div>

            <div className="flex gap-2">
              <Button type="submit" disabled={busy}>
                {busy && <Spinner />}
                {busy ? "Activating…" : "Verify and enable 2FA"}
              </Button>
              <Button
                type="button"
                variant="outline"
                onClick={() => {
                  setPendingSecret(null);
                  setConfirmCode("");
                }}
              >
                Cancel
              </Button>
            </div>
          </form>
        ) : (
          <form
            onSubmit={(e) => void handleStartSetup(e)}
            className="flex flex-col gap-3 sm:flex-row sm:items-end"
          >
            <div className="flex-1 space-y-1.5">
              <Label htmlFor="setup-pw">Confirm current password to begin setup</Label>
              <Input
                id="setup-pw"
                type="password"
                required
                value={setupPassword}
                onChange={(e) => setSetupPassword(e.target.value)}
              />
            </div>
            <Button type="submit" disabled={busy}>
              Enable 2FA
            </Button>
          </form>
        )}
      </CardContent>
    </Card>
  );
}
