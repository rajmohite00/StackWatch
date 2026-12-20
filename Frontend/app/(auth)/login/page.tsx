"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Eye, EyeOff } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { FormSkeleton } from "@/components/feedback/loading-skeletons";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError } from "@/lib/api/errors";
import { authKeys, authMeQueryOptions, login, verifyTwoFactorLogin } from "@/lib/api/queries/auth";

function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const queryClient = useQueryClient();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [challengeToken, setChallengeToken] = useState<string | null>(null);
  const [twoFactorCode, setTwoFactorCode] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function completeRedirect() {
    await queryClient.invalidateQueries({ queryKey: authKeys.me });
    const me = await queryClient.fetchQuery(authMeQueryOptions());
    const next = searchParams.get("next");
    if (next && next.startsWith("/") && !next.startsWith("//")) {
      router.push(next);
    } else if (me.organizations[0]) {
      router.push(`/o/${me.organizations[0].slug}`);
    } else {
      router.push("/onboarding");
    }
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setErrorMsg(null);
    setSubmitting(true);
    try {
      const res = await login({ email, password });
      if (res.requires_2fa && res.challenge_token) {
        setChallengeToken(res.challenge_token);
        setTwoFactorCode("");
        return;
      }
      await completeRedirect();
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorMsg(err.message);
      } else {
        toast.error("Unable to sign in right now");
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function handleVerify2fa(e: React.FormEvent) {
    e.preventDefault();
    if (!challengeToken) return;
    setErrorMsg(null);
    setSubmitting(true);
    try {
      await verifyTwoFactorLogin(challengeToken, twoFactorCode.trim());
      await completeRedirect();
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorMsg(err.message);
      } else {
        toast.error("Unable to verify two-factor code");
      }
    } finally {
      setSubmitting(false);
    }
  }

  if (challengeToken) {
    return (
      <Card>
        <CardHeader>
          <CardTitle className="text-xl tracking-[-0.01em]">Two-factor verification</CardTitle>
          <CardDescription>
            Enter the 6-digit code from your authenticator app or one of your recovery codes
            (`XXXX-XXXX`).
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={(e) => void handleVerify2fa(e)} className="space-y-4">
            {errorMsg && (
              <p
                role="alert"
                className="sw-fade-in rounded-lg border border-status-down/20 bg-status-down-soft px-3 py-2.5 text-sm text-status-down"
              >
                {errorMsg}
              </p>
            )}
            <div className="space-y-1.5">
              <Label htmlFor="two-factor-code">Verification or recovery code</Label>
              <Input
                id="two-factor-code"
                type="text"
                required
                autoComplete="one-time-code"
                placeholder="123456 or ABCD-EFGH"
                value={twoFactorCode}
                onChange={(e) => setTwoFactorCode(e.target.value)}
              />
            </div>
            <Button type="submit" className="w-full" disabled={submitting}>
              {submitting && <Spinner />}
              {submitting ? "Verifying…" : "Verify and sign in"}
            </Button>
            <Button
              type="button"
              variant="outline"
              className="w-full"
              onClick={() => {
                setChallengeToken(null);
                setTwoFactorCode("");
                setErrorMsg(null);
              }}
            >
              Back to password sign-in
            </Button>
          </form>
        </CardContent>
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-xl tracking-[-0.01em]">Sign in</CardTitle>
        <CardDescription>Enter your email and password to access your workspaces.</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
          {errorMsg && (
            <p
              role="alert"
              className="sw-fade-in rounded-lg border border-status-down/20 bg-status-down-soft px-3 py-2.5 text-sm text-status-down"
            >
              {errorMsg}
            </p>
          )}
          <div className="space-y-1.5">
            <Label htmlFor="email">Email</Label>
            <Input
              id="email"
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>
          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <Label htmlFor="password">Password</Label>
              <Link href="/forgot-password" className="text-xs text-accent hover:underline">
                Forgot password?
              </Link>
            </div>
            <div className="relative">
              <Input
                id="password"
                type={showPassword ? "text" : "password"}
                required
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="pr-10"
              />
              <button
                type="button"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label={showPassword ? "Hide password" : "Show password"}
                className="absolute inset-y-0 right-0 flex w-10 items-center justify-center text-muted hover:text-text"
              >
                {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </div>
          <Button type="submit" className="w-full" disabled={submitting}>
            {submitting && <Spinner />}
            {submitting ? "Signing in…" : "Sign in"}
          </Button>
          <p className="text-center text-sm text-muted">
            New to StackWatch?{" "}
            <Link href="/signup" className="font-medium text-accent hover:underline">
              Create an account
            </Link>
          </p>
        </form>
      </CardContent>
    </Card>
  );
}

export default function LoginPage() {
  return (
    <Suspense fallback={<FormSkeleton fields={2} />}>
      <LoginForm />
    </Suspense>
  );
}
