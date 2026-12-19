"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useCurrentUser } from "@/hooks/use-current-user";
import { ApiError } from "@/lib/api/errors";
import { authKeys } from "@/lib/api/queries/auth";
import { acceptInvitation, orgKeys } from "@/lib/api/queries/organizations";

export default function AcceptInvitePage() {
  const params = useParams<{ token: string }>();
  const router = useRouter();
  const queryClient = useQueryClient();
  const { user, isLoading } = useCurrentUser();
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [accepting, setAccepting] = useState(false);

  async function handleAccept() {
    setErrorMsg(null);
    setAccepting(true);
    try {
      const org = await acceptInvitation(params.token);
      await queryClient.invalidateQueries({ queryKey: authKeys.me });
      await queryClient.invalidateQueries({ queryKey: orgKeys.list });
      toast.success(`Joined ${org.name}`);
      router.push(`/o/${org.slug}`);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Unable to accept invitation.");
    } finally {
      setAccepting(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-xl tracking-[-0.01em]">Organization invitation</CardTitle>
        <CardDescription>Accept this invitation to join the organization.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {errorMsg && (
          <p role="alert" className="sw-fade-in rounded-lg border border-status-down/20 bg-status-down-soft px-3 py-2.5 text-sm text-status-down">
            {errorMsg}
          </p>
        )}
        {isLoading ? (
          <p className="text-sm text-muted">Checking session…</p>
        ) : user ? (
          <div className="space-y-3">
            <p className="text-sm text-muted">
              Signed in as <span className="font-medium text-text">{user.email}</span>.
            </p>
            <Button type="button" className="w-full" disabled={accepting} onClick={() => void handleAccept()}>
              {accepting && <Spinner />}
              {accepting ? "Joining…" : "Accept invitation"}
            </Button>
          </div>
        ) : (
          <div className="space-y-3">
            <p className="text-sm text-muted">
              Sign in or create an account with the invited email address to continue.
            </p>
            <div className="flex gap-2">
              <Button asChild className="flex-1">
                <Link href={`/login?next=${encodeURIComponent(`/invite/${params.token}`)}`}>
                  Sign in
                </Link>
              </Button>
              <Button asChild variant="outline" className="flex-1">
                <Link href="/signup">Create account</Link>
              </Button>
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
