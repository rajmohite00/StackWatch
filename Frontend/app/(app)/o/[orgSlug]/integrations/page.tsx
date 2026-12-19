"use client";

import { ListSkeleton } from "@/components/feedback/loading-skeletons";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, ExternalLink, GitBranch, Lock, RefreshCw, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { RelativeTime } from "@/components/feedback/relative-time";
import { PageHeader } from "@/components/layout/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useActiveOrg } from "@/hooks/use-active-org";
import { ApiError } from "@/lib/api/errors";
import {
  disconnectGithubInstallation,
  getGithubInstallUrl,
  githubInstallationsQueryOptions,
  githubKeys,
  installationRepositoriesQueryOptions,
  syncGithubInstallation,
  type GithubAppKind,
  type GithubInstallationRead,
} from "@/lib/api/queries/github";
import { can } from "@/lib/permissions";

function InstallationRepositoriesList({ installation }: { installation: GithubInstallationRead }) {
  const reposQuery = useQuery(installationRepositoriesQueryOptions(installation.id));
  if (reposQuery.isLoading) {
    return <ListSkeleton rows={2} />;
  }
  if (reposQuery.error || !reposQuery.data) {
    return <p className="text-xs text-muted">Unable to load repositories.</p>;
  }
  if (reposQuery.data.length === 0) {
    return (
      <p className="text-xs text-muted">
        No repositories synced yet. Click Sync repositories if you recently granted access.
      </p>
    );
  }

  return (
    <div className="grid gap-2 sm:grid-cols-2">
      {reposQuery.data.map((repo) => (
        <div
          key={repo.id}
          className="flex items-center justify-between gap-2 rounded-lg border border-border bg-background px-3 py-2 text-xs"
        >
          <div className="min-w-0">
            <a
              href={repo.html_url}
              target="_blank"
              rel="noreferrer"
              className="flex items-center gap-1 truncate font-medium text-text hover:underline"
            >
              <span className="truncate">{repo.full_name}</span>
              <ExternalLink className="h-3 w-3 shrink-0 text-muted" />
            </a>
            <span className="font-mono text-[11px] text-muted">{repo.default_branch}</span>
          </div>
          <div className="flex shrink-0 items-center gap-1">
            {repo.is_private && <Lock className="h-3 w-3 text-muted" />}
            {repo.covered_by.map((kind) => (
              <Badge key={kind} variant="secondary" className="text-[10px]">
                {kind === "core" ? "Core" : "Code"}
              </Badge>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}

function IntegrationsContent() {
  const searchParams = useSearchParams();
  const queryClient = useQueryClient();
  const { org } = useActiveOrg();
  const orgId = org?.id ?? "";

  const [connectingApp, setConnectingApp] = useState<GithubAppKind | null>(null);
  const [syncingId, setSyncingId] = useState<string | null>(null);
  const [disconnectingId, setDisconnectingId] = useState<string | null>(null);

  const githubStatus = searchParams.get("github");
  const githubError = searchParams.get("github_error");

  useEffect(() => {
    if (githubStatus === "connected") {
      toast.success("GitHub installation connected. Syncing repositories…");
    } else if (githubStatus === "requested") {
      toast.info("Waiting for GitHub organization owner approval");
    } else if (githubError) {
      toast.error(`GitHub connection failed: ${githubError.replace(/_/g, " ")}`);
    }
  }, [githubStatus, githubError]);

  const canManage = can(org?.role, "manage_integrations");
  const installationsQuery = useQuery({
    ...githubInstallationsQueryOptions(orgId),
    enabled: Boolean(orgId) && canManage,
  });

  if (!org) return null;

  if (!canManage) {
    return (
      <Card>
        <CardContent className="py-8 text-center text-sm text-muted">
          Only organization admins or owners can view and manage GitHub integrations.
        </CardContent>
      </Card>
    );
  }

  async function handleConnect(app: GithubAppKind) {
    setConnectingApp(app);
    try {
      const url = await getGithubInstallUrl(orgId, app);
      window.location.assign(url);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Unable to start GitHub installation.");
      setConnectingApp(null);
    }
  }

  async function handleSync(instId: string) {
    setSyncingId(instId);
    try {
      await syncGithubInstallation(instId);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: githubKeys.installations(orgId) }),
        queryClient.invalidateQueries({ queryKey: githubKeys.repositories(instId) }),
      ]);
      toast.success("Repository sync queued");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to queue repository sync.");
    } finally {
      setSyncingId(null);
    }
  }

  const installations = installationsQuery.data ?? [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Integrations"
        description="Connect StackWatch GitHub Apps to track deployments and workflow runs."
        actions={
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              size="sm"
              disabled={connectingApp !== null}
              onClick={() => void handleConnect("core")}
            >
              <GitBranch className="h-4 w-4" />
              <span>
                {connectingApp === "core" ? "Redirecting…" : "Install Core App"}
              </span>
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={connectingApp !== null}
              onClick={() => void handleConnect("code_access")}
            >
              <span>
                {connectingApp === "code_access"
                  ? "Redirecting…"
                  : "Install Code Access App"}
              </span>
            </Button>
          </div>
        }
      />

      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">StackWatch Core (Read-only)</CardTitle>
            <CardDescription>
              Reads repository metadata, GitHub Deployments, and GitHub Actions workflow runs. Never reads source files or opens PRs.
            </CardDescription>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-base">StackWatch Code Access (Optional)</CardTitle>
            <CardDescription>
              Required for push-to-branch deployment inference and optional source-backed AI fixes in future releases.
            </CardDescription>
          </CardHeader>
        </Card>
      </div>

      {installationsQuery.isLoading ? (
        <ListSkeleton rows={3} />
      ) : installationsQuery.error ? (
        <ErrorState
          error={installationsQuery.error}
          onRetry={() => void installationsQuery.refetch()}
        />
      ) : installations.length === 0 ? (
        <EmptyState
          icon={GitBranch}
          title="No GitHub installations linked"
          description="Install StackWatch Core on your GitHub account or organization to connect repositories to projects."
          action={
            <Button type="button" size="sm" onClick={() => void handleConnect("core")}>
              Install Core App
            </Button>
          }
        />
      ) : (
        <div className="space-y-4">
          {installations.map((inst) => (
            <Card key={inst.id}>
              <CardHeader className="flex flex-row items-center justify-between gap-4 space-y-0">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <CardTitle className="text-base">{inst.account_login}</CardTitle>
                    <Badge variant="default">
                      {inst.app_kind === "core" ? "Core App" : "Code Access App"}
                    </Badge>
                    {inst.suspended_at ? (
                      <Badge variant="destructive">Suspended</Badge>
                    ) : (
                      <Badge variant="success">
                        <CheckCircle2 className="h-3 w-3" />
                        <span>Active</span>
                      </Badge>
                    )}
                  </div>
                  <CardDescription>
                    {inst.account_type} • {inst.repository_count} repositories • linked{" "}
                    <RelativeTime value={inst.created_at} />
                  </CardDescription>
                </div>

                <div className="flex items-center gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={syncingId === inst.id || disconnectingId === inst.id}
                    onClick={() => void handleSync(inst.id)}
                  >
                    <RefreshCw
                      className={`h-3.5 w-3.5 ${syncingId === inst.id ? "animate-spin" : ""}`}
                    />
                    <span>{syncingId === inst.id ? "Syncing…" : "Sync repositories"}</span>
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    className="text-status-down hover:bg-status-down/10 hover:text-status-down"
                    disabled={disconnectingId === inst.id || syncingId === inst.id}
                    onClick={async () => {
                      setDisconnectingId(inst.id);
                      try {
                        await disconnectGithubInstallation(inst.id);
                        if (org) {
                          await queryClient.invalidateQueries({
                            queryKey: githubKeys.installations(org.id),
                          });
                        }
                        toast.success(`Disconnected ${inst.account_login}.`);
                      } catch (err) {
                        toast.error(
                          err instanceof ApiError
                            ? err.message
                            : "Unable to disconnect GitHub installation."
                        );
                      } finally {
                        setDisconnectingId(null);
                      }
                    }}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    <span>{disconnectingId === inst.id ? "Removing…" : "Disconnect"}</span>
                  </Button>
                </div>
              </CardHeader>
              <CardContent>
                <InstallationRepositoriesList installation={inst} />
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}

export default function IntegrationsPage() {
  return (
    <Suspense fallback={<Skeleton className="h-64 w-full" />}>
      <IntegrationsContent />
    </Suspense>
  );
}
