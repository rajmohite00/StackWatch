"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { CheckCircle2, XCircle } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { FormSkeleton } from "@/components/feedback/loading-skeletons";
import { ApiError } from "@/lib/api/errors";
import { confirmNotificationRecipient } from "@/lib/api/queries/notifications";

function ConfirmRecipientContent() {
  const searchParams = useSearchParams();
  const token = searchParams.get("token") || "";
  const triggeredRef = useRef(false);

  const [status, setStatus] = useState<"loading" | "success" | "error">(
    token ? "loading" : "error"
  );
  const [confirmedEmail, setConfirmedEmail] = useState<string | null>(null);
  const [message, setMessage] = useState<string>(
    token ? "Confirming your notification subscription…" : "Confirmation token is missing."
  );

  useEffect(() => {
    if (!token || triggeredRef.current) return;
    triggeredRef.current = true;
    confirmNotificationRecipient(token)
      .then((res) => {
        setStatus("success");
        setConfirmedEmail(res.email);
        setMessage("Your email address is now confirmed and will receive StackWatch alerts.");
      })
      .catch((err) => {
        setStatus("error");
        setMessage(
          err instanceof ApiError ? err.message : "Confirmation link is invalid or expired."
        );
      });
  }, [token]);

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-xl tracking-[-0.01em]">Notification recipient confirmation</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex items-start gap-2.5">
          {status === "success" && (
            <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-status-up" />
          )}
          {status === "error" && (
            <XCircle className="mt-0.5 h-5 w-5 shrink-0 text-status-down" />
          )}
          <div className="space-y-1">
            {confirmedEmail && (
              <p className="font-mono text-xs text-muted">{confirmedEmail}</p>
            )}
            <p className={status === "error" ? "text-sm text-status-down" : "text-sm text-text"}>
              {message}
            </p>
          </div>
        </div>
        <Link href="/login" className="inline-block text-sm font-medium text-accent hover:underline">
          Go to StackWatch
        </Link>
      </CardContent>
    </Card>
  );
}

export default function ConfirmRecipientPage() {
  return (
    <Suspense fallback={<FormSkeleton fields={1} />}>
      <ConfirmRecipientContent />
    </Suspense>
  );
}
