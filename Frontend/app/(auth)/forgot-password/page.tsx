"use client";

import Link from "next/link";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError } from "@/lib/api/errors";
import { forgotPassword } from "@/lib/api/queries/auth";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setErrorMsg(null);
    setSubmitting(true);
    try {
      await forgotPassword(email);
      setSent(true);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Unable to process request.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-xl tracking-[-0.01em]">Reset your password</CardTitle>
        <CardDescription>
          Enter your email address and we will send a password reset link if an account exists.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {sent ? (
          <div className="space-y-4">
            <p className="text-sm text-text">
              If an account is registered for <span className="font-medium">{email}</span>, a reset
              link has been sent. Check your inbox within 30 minutes.
            </p>
            <Link href="/login" className="block text-sm font-medium text-accent hover:underline">
              Back to sign in
            </Link>
          </div>
        ) : (
          <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
            {errorMsg && (
              <p role="alert" className="sw-fade-in rounded-lg border border-status-down/20 bg-status-down-soft px-3 py-2.5 text-sm text-status-down">
                {errorMsg}
              </p>
            )}
            <div className="space-y-1.5">
              <Label htmlFor="email">Email</Label>
              <Input
                id="email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </div>
            <Button type="submit" className="w-full" disabled={submitting}>
              {submitting && <Spinner />}
              {submitting ? "Sending link…" : "Send reset link"}
            </Button>
            <p className="text-center text-sm text-muted">
              <Link href="/login" className="text-accent hover:underline">
                Return to sign in
              </Link>
            </p>
          </form>
        )}
      </CardContent>
    </Card>
  );
}
