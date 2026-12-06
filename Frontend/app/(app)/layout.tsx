"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { useCurrentUser } from "@/hooks/use-current-user";
import { ApiError } from "@/lib/api/errors";
import { resendVerification } from "@/lib/api/queries/auth";

export default function AuthenticatedLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const { user, isLoading, error } = useCurrentUser();
  const [resending, setResending] = useState(false);

  useEffect(() => {
    if (!isLoading && error instanceof ApiError && error.status === 401) {
      router.replace(`/login?next=${encodeURIComponent(pathname || "/")}`);
    }
  }, [error, isLoading, pathname, router]);

  async function handleResend() {
    setResending(true);
    try {
      await resendVerification();
      toast.success("Verification email sent.");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Unable to resend verification email.");
    } finally {
      setResending(false);
    }
  }

  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-background p-6">
        <div className="h-8 w-48 animate-pulse rounded-md bg-border" />
      </div>
    );
  }

  if (!user) {
    return null;
  }

  return (
    <div className="min-h-screen bg-background">
      {!user.email_verified && (
        <div className="border-b border-status-degraded/30 bg-status-degraded/10 px-4 py-2 text-sm text-text">
          <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-2">
            <span>
              Verify your email address (<span className="font-medium">{user.email}</span>) to
              enable monitor creation and integrations.
            </span>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={resending}
              onClick={() => void handleResend()}
            >
              {resending ? "Sending…" : "Resend email"}
            </Button>
          </div>
        </div>
      )}
      {children}
    </div>
  );
}
