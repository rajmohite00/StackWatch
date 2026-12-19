"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { ShellSkeleton } from "@/components/feedback/loading-skeletons";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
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
      toast.success("Verification email sent");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Unable to resend verification email.");
    } finally {
      setResending(false);
    }
  }

  if (isLoading) {
    return <ShellSkeleton />;
  }

  if (!user) {
    return null;
  }

  return (
    <div className="min-h-screen bg-background">
      {!user.email_verified && (
        <div className="sw-fade-in border-b border-status-degraded/20 bg-status-degraded-soft px-4 py-2 text-[13px] text-text">
          <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-2">
            <span className="flex items-center gap-2">
              <span aria-hidden="true" className="h-1.5 w-1.5 shrink-0 rounded-full bg-status-degraded" />
              <span>
                Verify <span className="font-medium">{user.email}</span> to create monitors and
                connect integrations
              </span>
            </span>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={resending}
              onClick={() => void handleResend()}
            >
              {resending && <Spinner />}
              {resending ? "Sending…" : "Resend email"}
            </Button>
          </div>
        </div>
      )}
      {children}
    </div>
  );
}
