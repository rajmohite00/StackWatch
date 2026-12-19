"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { FormSkeleton } from "@/components/feedback/loading-skeletons";
import { ApiError } from "@/lib/api/errors";
import { verifyEmail } from "@/lib/api/queries/auth";

function VerifyEmailContent() {
  const searchParams = useSearchParams();
  const token = searchParams.get("token") || "";
  const [status, setStatus] = useState<"loading" | "success" | "error">(
    token ? "loading" : "error"
  );
  const [message, setMessage] = useState<string>(
    token ? "Verifying your email address…" : "Verification token is missing."
  );

  useEffect(() => {
    if (!token) return;
    let active = true;
    verifyEmail(token)
      .then(() => {
        if (!active) return;
        setStatus("success");
        setMessage("Your email address has been verified.");
      })
      .catch((err) => {
        if (!active) return;
        setStatus("error");
        setMessage(err instanceof ApiError ? err.message : "Verification link is invalid or expired.");
      });
    return () => {
      active = false;
    };
  }, [token]);

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-xl tracking-[-0.01em]">Email verification</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <p className={status === "error" ? "text-sm text-status-down" : "text-sm text-text"}>
          {message}
        </p>
        <Link href="/login" className="inline-block text-sm font-medium text-accent hover:underline">
          Continue to StackWatch
        </Link>
      </CardContent>
    </Card>
  );
}

export default function VerifyEmailPage() {
  return (
    <Suspense fallback={<FormSkeleton fields={1} />}>
      <VerifyEmailContent />
    </Suspense>
  );
}
