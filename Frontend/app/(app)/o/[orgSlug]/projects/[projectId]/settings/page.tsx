"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { CopyButton } from "@/components/feedback/copy-button";
import { ErrorState } from "@/components/feedback/error-state";
import { RelativeTime } from "@/components/feedback/relative-time";
import { TypedConfirmDialog } from "@/components/feedback/typed-confirm-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { useActiveOrg } from "@/hooks/use-active-org";
import { ApiError } from "@/lib/api/errors";
import {
  connectProjectRepository,
  disconnectProjectRepository,
  githubInstallationsQueryOptions,
  grantProjectCodeAccess,
  installationRepositoriesQueryOptions,
  revokeProjectCodeAccess,
  type CodeAccessScope,
} from "@/lib/api/queries/github";
import { monitorsListQueryOptions } from "@/lib/api/queries/monitors";
import {
  createDeployToken,
  createMaintenanceWindow,
  deleteMaintenanceWindow,
  deleteProject,
  deployTokensQueryOptions,
  projectDetailQueryOptions,
  projectKeys,
  projectMaintenanceWindowsQueryOptions,
  revokeDeployToken,
  updateProject,
} from "@/lib/api/queries/projects";
import type { components } from "@/lib/api/schema";
import { can } from "@/lib/permissions";

type DeploymentSourceMode = components["schemas"]["DeploymentSourceMode"];

function toLocalDateTimeInput(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export default function ProjectSettingsPage() {
  const params = useParams<{ orgSlug: string; projectId: string }>();
  const router = useRouter();
  const queryClient = useQueryClient();
  const { org } = useActiveOrg();

  const projectQuery = useQuery(projectDetailQueryOptions(params.projectId));
  const isAdmin = can(org?.role, "manage_deploy_tokens");
  const canEdit = can(org?.role, "manage_monitors");

  const tokensQuery = useQuery({
    ...deployTokensQueryOptions(params.projectId),
    enabled: isAdmin,
  });
  const maintenanceWindowsQuery = useQuery({
    ...projectMaintenanceWindowsQueryOptions(params.projectId),
    enabled: Boolean(params.projectId),
  });
  const monitorsQuery = useQuery({
    ...monitorsListQueryOptions(params.projectId),
    enabled: canEdit && Boolean(params.projectId),
  });
  const installationsQuery = useQuery({
    ...githubInstallationsQueryOptions(org?.id ?? ""),
    enabled: isAdmin && Boolean(org?.id),
  });
  const coreInstallation = (installationsQuery.data ?? []).find((i) => !i.removed_at);
  const reposQuery = useQuery({
    ...installationRepositoriesQueryOptions(coreInstallation?.id ?? ""),
    enabled: Boolean(coreInstallation?.id),
  });

  const [name, setName] = useState("");
  const [productionUrl, setProductionUrl] = useState("");
  const [environment, setEnvironment] = useState("production");
  const [description, setDescription] = useState("");
  const [aiEnabled, setAiEnabled] = useState(true);
  const [saving, setSaving] = useState(false);

  const [publicStatusEnabled, setPublicStatusEnabled] = useState(false);
  const [publicStatusSlug, setPublicStatusSlug] = useState("");
  const [publicStatusTitle, setPublicStatusTitle] = useState("");
  const [publicStatusDescription, setPublicStatusDescription] = useState("");
  const [savingPublicStatus, setSavingPublicStatus] = useState(false);

  const [selectedRepoId, setSelectedRepoId] = useState("");
  const [deploymentSource, setDeploymentSource] =
    useState<DeploymentSourceMode>("github_deployments");
  const [deploymentBranch, setDeploymentBranch] = useState("");
  const [deploymentWorkflow, setDeploymentWorkflow] = useState("");
  const [savingRepo, setSavingRepo] = useState(false);

  const [codeScope, setCodeScope] = useState<CodeAccessScope>("read");
  const [codeAck, setCodeAck] = useState(false);
  const [savingCodeAccess, setSavingCodeAccess] = useState(false);

  const [tokenName, setTokenName] = useState("");
  const [creatingToken, setCreatingToken] = useState(false);
  const [revealedToken, setRevealedToken] = useState<string | null>(null);

  const [maintTitle, setMaintTitle] = useState("");
  const [maintReason, setMaintReason] = useState("");
  const [maintStartsAt, setMaintStartsAt] = useState(() => toLocalDateTimeInput(new Date()));
  const [maintEndsAt, setMaintEndsAt] = useState(() =>
    toLocalDateTimeInput(new Date(Date.now() + 60 * 60 * 1000))
  );
  const [maintMonitorIds, setMaintMonitorIds] = useState<string[]>([]);
  const [savingMaint, setSavingMaint] = useState(false);

  const [threshErrorRatePct, setThreshErrorRatePct] = useState("2");
  const [threshMinFailed, setThreshMinFailed] = useState("3");
  const [threshP95Ratio, setThreshP95Ratio] = useState("1.3");
  const [threshP95MinDiff, setThreshP95MinDiff] = useState("100");
  const [threshP50Ratio, setThreshP50Ratio] = useState("1.25");
  const [threshP50MinDiff, setThreshP50MinDiff] = useState("50");
  const [thresh5xxPct, setThresh5xxPct] = useState("5");
  const [threshMinBefore, setThreshMinBefore] = useState("20");
  const [threshMinAfterEarly, setThreshMinAfterEarly] = useState("10");
  const [threshMinAfterFinal, setThreshMinAfterFinal] = useState("20");
  const [savingThresholds, setSavingThresholds] = useState(false);

  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const project = projectQuery.data;

  useEffect(() => {
    if (project) {
      setName(project.name);
      setProductionUrl(project.production_url ?? "");
      setEnvironment(project.environment);
      setDescription(project.description ?? "");
      setAiEnabled(project.ai_enabled);
      setPublicStatusEnabled(project.public_status_enabled);
      setPublicStatusSlug(project.public_status_slug ?? project.slug);
      setPublicStatusTitle(project.public_status_title ?? "");
      setPublicStatusDescription(project.public_status_description ?? "");
      const linkedRepoId =
        project.repository && typeof project.repository.id === "string"
          ? project.repository.id
          : "";
      setSelectedRepoId(linkedRepoId);
      setDeploymentSource(project.deployment_source ?? "api_only");
      setDeploymentBranch(project.deployment_branch ?? "");
      setDeploymentWorkflow(project.deployment_workflow_name ?? "");
      if (project.regression_thresholds) {
        const rt = project.regression_thresholds;
        setThreshErrorRatePct(String(Number(((rt.error_rate_delta ?? 0.02) * 100).toFixed(2))));
        setThreshMinFailed(String(rt.error_rate_min_failed_checks ?? 3));
        setThreshP95Ratio(String(rt.p95_ratio ?? 1.3));
        setThreshP95MinDiff(String(rt.p95_min_diff_ms ?? 100));
        setThreshP50Ratio(String(rt.p50_ratio ?? 1.25));
        setThreshP50MinDiff(String(rt.p50_min_diff_ms ?? 50));
        setThresh5xxPct(String(Number(((rt.new_5xx_after_min_share ?? 0.05) * 100).toFixed(2))));
        setThreshMinBefore(String(rt.min_before_samples ?? 20));
        setThreshMinAfterEarly(String(rt.min_after_samples_early ?? 10));
        setThreshMinAfterFinal(String(rt.min_after_samples_final ?? 20));
      }
    }
  }, [project]);

  if (projectQuery.error) {
    return <ErrorState error={projectQuery.error} onRetry={() => void projectQuery.refetch()} />;
  }
  if (!project) return null;

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      await updateProject(params.projectId, {
        name,
        production_url: productionUrl.trim() || null,
        environment,
        description: description.trim() || null,
        ...(isAdmin ? { ai_enabled: aiEnabled } : {}),
      });
      await queryClient.invalidateQueries({ queryKey: projectKeys.detail(params.projectId) });
      toast.success("Project updated");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to update project.");
    } finally {
      setSaving(false);
    }
  }

  async function handleSavePublicStatus(e: React.FormEvent) {
    e.preventDefault();
    setSavingPublicStatus(true);
    try {
      await updateProject(params.projectId, {
        public_status_enabled: publicStatusEnabled,
        public_status_slug: publicStatusSlug.trim() || null,
        public_status_title: publicStatusTitle.trim() || null,
        public_status_description: publicStatusDescription.trim() || null,
      });
      await queryClient.invalidateQueries({ queryKey: projectKeys.detail(params.projectId) });
      toast.success("Public status page settings saved");
    } catch (err) {
      toast.error(
        err instanceof ApiError ? err.message : "Failed to save public status page settings."
      );
    } finally {
      setSavingPublicStatus(false);
    }
  }

  async function handleSaveRegressionThresholds(e: React.FormEvent) {
    e.preventDefault();
    setSavingThresholds(true);
    try {
      await updateProject(params.projectId, {
        regression_thresholds: {
          error_rate_delta: Number(threshErrorRatePct) / 100,
          error_rate_min_failed_checks: Math.round(Number(threshMinFailed)),
          p95_ratio: Number(threshP95Ratio),
          p95_min_diff_ms: Math.round(Number(threshP95MinDiff)),
          p50_ratio: Number(threshP50Ratio),
          p50_min_diff_ms: Math.round(Number(threshP50MinDiff)),
          new_5xx_after_min_share: Number(thresh5xxPct) / 100,
          min_before_samples: Math.round(Number(threshMinBefore)),
          min_after_samples_early: Math.round(Number(threshMinAfterEarly)),
          min_after_samples_final: Math.round(Number(threshMinAfterFinal)),
        },
      });
      await queryClient.invalidateQueries({ queryKey: projectKeys.detail(params.projectId) });
      toast.success("Regression thresholds updated");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to save regression thresholds.");
    } finally {
      setSavingThresholds(false);
    }
  }

  async function handleResetRegressionThresholds() {
    setSavingThresholds(true);
    try {
      await updateProject(params.projectId, { regression_thresholds: null });
      await queryClient.invalidateQueries({ queryKey: projectKeys.detail(params.projectId) });
      toast.success("Regression thresholds reset to platform defaults");
    } catch (err) {
      toast.error(
        err instanceof ApiError ? err.message : "Failed to reset regression thresholds."
      );
    } finally {
      setSavingThresholds(false);
    }
  }

  async function handleConnectRepo(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedRepoId) return;
    setSavingRepo(true);
    try {
      await connectProjectRepository(params.projectId, {
        repository_id: selectedRepoId,
        deployment_source: deploymentSource,
        deployment_branch: deploymentBranch.trim() || null,
        deployment_workflow_name: deploymentWorkflow.trim() || null,
      });
      await queryClient.invalidateQueries({ queryKey: projectKeys.detail(params.projectId) });
      toast.success("Repository connection updated");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to connect repository.");
    } finally {
      setSavingRepo(false);
    }
  }

  async function handleDisconnectRepo() {
    setSavingRepo(true);
    try {
      await disconnectProjectRepository(params.projectId);
      setSelectedRepoId("");
      setDeploymentSource("api_only");
      setDeploymentBranch("");
      setDeploymentWorkflow("");
      await queryClient.invalidateQueries({ queryKey: projectKeys.detail(params.projectId) });
      toast.success("Repository disconnected");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to disconnect repository.");
    } finally {
      setSavingRepo(false);
    }
  }

  async function handleGrantCodeAccess(e: React.FormEvent) {
    e.preventDefault();
    if (!codeAck) return;
    setSavingCodeAccess(true);
    try {
      await grantProjectCodeAccess(params.projectId, {
        scope: codeScope,
        acknowledge: true,
      });
      setCodeAck(false);
      await queryClient.invalidateQueries({ queryKey: projectKeys.detail(params.projectId) });
      toast.success("Source code access granted");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to grant code access.");
    } finally {
      setSavingCodeAccess(false);
    }
  }

  async function handleRevokeCodeAccess() {
    setSavingCodeAccess(true);
    try {
      await revokeProjectCodeAccess(params.projectId);
      await queryClient.invalidateQueries({ queryKey: projectKeys.detail(params.projectId) });
      toast.success("Source code access revoked and cached tokens purged");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to revoke code access.");
    } finally {
      setSavingCodeAccess(false);
    }
  }

  async function handleCreateToken(e: React.FormEvent) {
    e.preventDefault();
    setCreatingToken(true);
    try {
      const created = await createDeployToken(params.projectId, tokenName);
      setTokenName("");
      setRevealedToken(created.token);
      await queryClient.invalidateQueries({
        queryKey: projectKeys.deployTokens(params.projectId),
      });
      toast.success("Deploy token created. Copy it now — it will not be shown again.");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to create deploy token.");
    } finally {
      setCreatingToken(false);
    }
  }

  async function handleRevokeToken(tokenId: string) {
    try {
      await revokeDeployToken(params.projectId, tokenId);
      await queryClient.invalidateQueries({
        queryKey: projectKeys.deployTokens(params.projectId),
      });
      toast.success("Deploy token revoked");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to revoke token.");
    }
  }

  async function handleCreateMaintenanceWindow(e: React.FormEvent) {
    e.preventDefault();
    if (!maintStartsAt || !maintEndsAt) {
      toast.error("Please select start and end times");
      return;
    }
    const startDate = new Date(maintStartsAt);
    const endDate = new Date(maintEndsAt);
    if (Number.isNaN(startDate.getTime()) || Number.isNaN(endDate.getTime()) || endDate <= startDate) {
      toast.error("End time must be after start time");
      return;
    }
    setSavingMaint(true);
    try {
      await createMaintenanceWindow(params.projectId, {
        title: maintTitle.trim(),
        reason: maintReason.trim() || null,
        starts_at: startDate.toISOString(),
        ends_at: endDate.toISOString(),
        monitor_ids: maintMonitorIds.length > 0 ? maintMonitorIds : null,
      });
      await queryClient.invalidateQueries({
        queryKey: projectKeys.maintenanceWindows(params.projectId),
      });
      setMaintTitle("");
      setMaintReason("");
      setMaintMonitorIds([]);
      toast.success("Maintenance window scheduled");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to schedule maintenance window.");
    } finally {
      setSavingMaint(false);
    }
  }

  async function handleDeleteMaintenanceWindow(windowId: string) {
    try {
      await deleteMaintenanceWindow(params.projectId, windowId);
      await queryClient.invalidateQueries({
        queryKey: projectKeys.maintenanceWindows(params.projectId),
      });
      toast.success("Maintenance window removed");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to remove maintenance window.");
    }
  }

  async function handleDeleteProject() {
    setDeleting(true);
    try {
      await deleteProject(params.projectId);
      if (org) {
        await queryClient.invalidateQueries({ queryKey: projectKeys.list(org.id) });
        await queryClient.invalidateQueries({ queryKey: projectKeys.overview(org.id) });
      }
      toast.success("Project deleted");
      setDeleteOpen(false);
      router.push(`/o/${params.orgSlug}/projects`);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to delete project.");
    } finally {
      setDeleting(false);
    }
  }

  return (
    <div className="max-w-2xl space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Project details</CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={(e) => void handleSave(e)} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="ps-name">Name</Label>
              <Input
                id="ps-name"
                required
                maxLength={80}
                disabled={!canEdit}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="ps-url">Production URL</Label>
              <Input
                id="ps-url"
                type="url"
                disabled={!canEdit}
                value={productionUrl}
                onChange={(e) => setProductionUrl(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="ps-env">Environment</Label>
              <Input
                id="ps-env"
                required
                maxLength={40}
                disabled={!canEdit}
                value={environment}
                onChange={(e) => setEnvironment(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="ps-desc">Description</Label>
              <Textarea
                id="ps-desc"
                maxLength={500}
                disabled={!canEdit}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </div>
            <div className="flex items-center justify-between rounded-lg border border-border p-3">
              <div>
                <p className="text-sm font-medium text-text">AI incident analysis</p>
                <p className="text-xs text-muted">
                  Automatically run evidence-based analysis when incidents open.
                </p>
              </div>
              <Switch
                aria-label="Enable AI incident analysis"
                checked={aiEnabled}
                disabled={!isAdmin}
                onCheckedChange={setAiEnabled}
              />
            </div>
            {canEdit && (
              <Button type="submit" disabled={saving}>
                {saving && <Spinner />}
                {saving ? "Saving…" : "Save changes"}
              </Button>
            )}
          </form>
        </CardContent>
      </Card>

      {isAdmin && (
        <Card>
          <CardHeader>
            <CardTitle>GitHub repository &amp; deployment source</CardTitle>
            <CardDescription>
              Link a synchronized repository to automatically ingest deployments from GitHub.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {project.repository && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-background px-3 py-2 text-sm">
                <div>
                  <p className="font-medium text-text">
                    {String(project.repository.full_name ?? "Connected repository")}
                  </p>
                  <p className="text-xs text-muted">
                    Source: {project.deployment_source}
                    {project.repository.disconnected
                      ? " (coverage removed — check GitHub installation)"
                      : ""}
                  </p>
                </div>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={savingRepo}
                  onClick={() => void handleDisconnectRepo()}
                >
                  Disconnect
                </Button>
              </div>
            )}

            {(reposQuery.data ?? []).length === 0 ? (
              <p className="text-sm text-muted">
                No GitHub repositories available yet.{" "}
                <Link
                  href={`/o/${params.orgSlug}/integrations`}
                  className="font-medium text-accent underline underline-offset-2"
                >
                  Configure GitHub integrations
                </Link>{" "}
                first.
              </p>
            ) : (
              <form onSubmit={(e) => void handleConnectRepo(e)} className="space-y-3">
                <div className="space-y-1.5">
                  <Label htmlFor="ps-repo">Repository</Label>
                  <select
                    id="ps-repo"
                    value={selectedRepoId}
                    onChange={(e) => setSelectedRepoId(e.target.value)}
                    className="h-9 w-full rounded-md border border-border-strong bg-surface px-3 text-sm text-text"
                  >
                    <option value="">Select repository…</option>
                    {(reposQuery.data ?? []).map((repo) => (
                      <option key={repo.id} value={repo.id}>
                        {repo.full_name} ({repo.default_branch})
                      </option>
                    ))}
                  </select>
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor="ps-deploy-source">Deployment source</Label>
                  <select
                    id="ps-deploy-source"
                    value={deploymentSource}
                    onChange={(e) => setDeploymentSource(e.target.value as DeploymentSourceMode)}
                    className="h-9 w-full rounded-md border border-border-strong bg-surface px-3 text-sm text-text"
                  >
                    <option value="github_deployments">GitHub Deployments</option>
                    <option value="workflow_runs">GitHub Actions Workflow Runs</option>
                    <option value="push_to_branch">Push to Branch (requires Code Access App)</option>
                    <option value="api_only">Deploy Token API Only</option>
                  </select>
                </div>

                {(deploymentSource === "push_to_branch" || deploymentSource === "workflow_runs") && (
                  <div className="space-y-1.5">
                    <Label htmlFor="ps-deploy-branch">
                      Branch {deploymentSource === "workflow_runs" ? "(optional filter)" : ""}
                    </Label>
                    <Input
                      id="ps-deploy-branch"
                      value={deploymentBranch}
                      onChange={(e) => setDeploymentBranch(e.target.value)}
                      placeholder="main"
                      maxLength={255}
                    />
                  </div>
                )}

                {deploymentSource === "workflow_runs" && (
                  <div className="space-y-1.5">
                    <Label htmlFor="ps-deploy-workflow">Workflow name</Label>
                    <Input
                      id="ps-deploy-workflow"
                      required
                      value={deploymentWorkflow}
                      onChange={(e) => setDeploymentWorkflow(e.target.value)}
                      placeholder="Deploy Production"
                      maxLength={255}
                    />
                  </div>
                )}

                <Button type="submit" disabled={savingRepo || !selectedRepoId}>
                  {savingRepo && <Spinner />}
                  {savingRepo ? "Saving…" : "Save repository settings"}
                </Button>
              </form>
            )}
          </CardContent>
        </Card>
      )}

      {isAdmin && (
        <Card>
          <CardHeader>
            <CardTitle>Source code access</CardTitle>
            <CardDescription>
              Optionally allow StackWatch to inspect selected repository diffs and propose code
              changes on this project.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {project.code_access ? (
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-status-up/40 bg-diff-add-bg p-3 text-sm">
                <div className="space-y-0.5">
                  <div className="flex items-center gap-2">
                    <span className="font-medium text-text">Active grant</span>
                    <Badge variant="success">
                      {String(project.code_access.scope) === "read_write"
                        ? "Read & write"
                        : "Read only"}
                    </Badge>
                  </div>
                  {typeof project.code_access.granted_at === "string" && (
                    <p className="text-xs text-muted">
                      Granted <RelativeTime value={project.code_access.granted_at} />
                    </p>
                  )}
                </div>
                <Button
                  type="button"
                  variant="destructive"
                  size="sm"
                  disabled={savingCodeAccess}
                  onClick={() => void handleRevokeCodeAccess()}
                >
                  {savingCodeAccess && <Spinner />}
                  {savingCodeAccess ? "Revoking…" : "Revoke access"}
                </Button>
              </div>
            ) : (
              <p className="text-xs text-muted">
                No active code access grant. AI analyses currently run without reading repository
                source code.
              </p>
            )}

            {!project.repository ? (
              <p className="text-xs text-muted">
                Connect a repository covered by the StackWatch Code Access App above first.
              </p>
            ) : !Array.isArray(project.repository.covered_by) ||
              !project.repository.covered_by.includes("code_access") ? (
              <p className="text-xs text-muted">
                Install the{" "}
                <Link
                  href={`/o/${params.orgSlug}/integrations`}
                  className="text-accent hover:underline"
                >
                  StackWatch Code Access App
                </Link>{" "}
                on{" "}
                <span className="font-mono text-text">
                  {String(project.repository.full_name ?? "this repository")}
                </span>{" "}
                before granting access.
              </p>
            ) : (
              <form onSubmit={(e) => void handleGrantCodeAccess(e)} className="space-y-3">
                <div className="rounded-lg border border-border bg-background p-3 text-xs leading-relaxed text-muted">
                  <p className="font-medium text-text">Disclosure before granting source access</p>
                  <ul className="mt-1.5 list-disc space-y-1 pl-4">
                    <li>
                      Only selected non-sensitive file excerpts and deployment diffs (never{" "}
                      <code>.env*</code>, keys, lockfiles, or <code>.github/workflows</code>) are
                      sent to the configured LLM provider.
                    </li>
                    <li>
                      Revoking access immediately purges cached read tokens and scrubs stored source
                      excerpts.
                    </li>
                    <li>
                      <code>read_write</code> scope only permits creating draft pull requests on a
                      new branch after explicit admin approval.
                    </li>
                  </ul>
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor="ps-code-scope">Authorization scope</Label>
                  <select
                    id="ps-code-scope"
                    value={codeScope}
                    onChange={(e) => setCodeScope(e.target.value as CodeAccessScope)}
                    className="h-9 w-full rounded-md border border-border-strong bg-surface px-3 text-sm text-text"
                  >
                    <option value="read">
                      Read only (source-aware AI analysis &amp; code suggestions)
                    </option>
                    <option value="read_write">
                      Read &amp; write (includes draft PR creation after admin approval)
                    </option>
                  </select>
                </div>

                <label className="flex items-start gap-2 text-xs text-text">
                  <input
                    type="checkbox"
                    checked={codeAck}
                    onChange={(e) => setCodeAck(e.target.checked)}
                    className="mt-0.5 rounded border-border-strong"
                  />
                  <span>
                    I understand that selected source excerpts will be shared with the configured AI
                    provider for incident analysis and fix suggestions.
                  </span>
                </label>

                <Button type="submit" disabled={savingCodeAccess || !codeAck} size="sm">
                  {savingCodeAccess
                    ? "Granting…"
                    : project.code_access
                      ? "Update code access scope"
                      : "Grant source code access"}
                </Button>
              </form>
            )}
          </CardContent>
        </Card>
      )}

      {isAdmin && (
        <Card>
          <CardHeader>
            <CardTitle>Public status page</CardTitle>
            <CardDescription>
              Publish a read-only external status page showing monitor health and 90-day uptime
              without exposing URLs, headers, or AI analyses.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <form onSubmit={(e) => void handleSavePublicStatus(e)} className="space-y-4">
              <div className="flex items-center justify-between rounded-lg border border-border p-3">
                <div>
                  <p className="text-sm font-medium text-text">Enable public status page</p>
                  <p className="text-xs text-muted">
                    Accessible without authentication at <code>/status/{publicStatusSlug || project.slug}</code>.
                  </p>
                </div>
                <Switch
                  aria-label="Enable public status page"
                  checked={publicStatusEnabled}
                  onCheckedChange={setPublicStatusEnabled}
                />
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label htmlFor="ps-status-slug">Public slug</Label>
                  <Input
                    id="ps-status-slug"
                    minLength={3}
                    maxLength={64}
                    placeholder={project.slug}
                    value={publicStatusSlug}
                    onChange={(e) => setPublicStatusSlug(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="ps-status-title">Custom title (optional)</Label>
                  <Input
                    id="ps-status-title"
                    maxLength={120}
                    placeholder={project.name}
                    value={publicStatusTitle}
                    onChange={(e) => setPublicStatusTitle(e.target.value)}
                  />
                </div>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="ps-status-desc">Public subtitle (optional)</Label>
                <Textarea
                  id="ps-status-desc"
                  rows={2}
                  maxLength={500}
                  placeholder="Real-time uptime and incident status for customers."
                  value={publicStatusDescription}
                  onChange={(e) => setPublicStatusDescription(e.target.value)}
                />
              </div>

              <div className="flex flex-wrap items-center gap-3">
                <Button type="submit" disabled={savingPublicStatus}>
                  {savingPublicStatus && <Spinner />}
                  {savingPublicStatus ? "Saving…" : "Save status page settings"}
                </Button>
                {project.public_status_enabled && project.public_status_slug && (
                  <Button asChild type="button" variant="outline" size="sm">
                    <Link
                      href={`/status/${project.public_status_slug}`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      Open public status page
                    </Link>
                  </Button>
                )}
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Maintenance windows</CardTitle>
          <CardDescription>
            Checks executed inside an active maintenance window are excluded from uptime percentages
            and do not trigger incidents or alerts.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {canEdit && (
            <form
              onSubmit={(e) => void handleCreateMaintenanceWindow(e)}
              className="space-y-3 rounded-lg border border-border p-3"
            >
              <div className="space-y-1.5">
                <Label htmlFor="mw-title">Title</Label>
                <Input
                  id="mw-title"
                  required
                  maxLength={120}
                  placeholder="Database primary upgrade"
                  value={maintTitle}
                  onChange={(e) => setMaintTitle(e.target.value)}
                />
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label htmlFor="mw-starts">Starts at</Label>
                  <Input
                    id="mw-starts"
                    type="datetime-local"
                    required
                    value={maintStartsAt}
                    onChange={(e) => setMaintStartsAt(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="mw-ends">Ends at</Label>
                  <Input
                    id="mw-ends"
                    type="datetime-local"
                    required
                    value={maintEndsAt}
                    onChange={(e) => setMaintEndsAt(e.target.value)}
                  />
                </div>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="mw-reason">Reason (optional)</Label>
                <Input
                  id="mw-reason"
                  maxLength={500}
                  placeholder="Rolling PostgreSQL major version migration"
                  value={maintReason}
                  onChange={(e) => setMaintReason(e.target.value)}
                />
              </div>
              {(monitorsQuery.data ?? []).length > 0 && (
                <div className="space-y-1.5">
                  <Label>Scope (leave unchecked for all project monitors)</Label>
                  <div className="flex flex-wrap gap-2">
                    {(monitorsQuery.data ?? []).map((mon) => {
                      const selected = maintMonitorIds.includes(mon.id);
                      return (
                        <button
                          key={mon.id}
                          type="button"
                          onClick={() =>
                            setMaintMonitorIds((prev) =>
                              selected ? prev.filter((id) => id !== mon.id) : [...prev, mon.id]
                            )
                          }
                          className={`rounded-md border px-2.5 py-1 text-xs transition-colors ${
                            selected
                              ? "border-primary bg-primary/10 text-text"
                              : "border-border bg-surface text-muted hover:text-text"
                          }`}
                        >
                          {mon.name}
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}
              <Button type="submit" size="sm" disabled={savingMaint}>
                {savingMaint && <Spinner />}
                {savingMaint ? "Scheduling…" : "Schedule maintenance window"}
              </Button>
            </form>
          )}

          <div className="space-y-2">
            {(maintenanceWindowsQuery.data ?? []).length === 0 ? (
              <p className="text-xs text-muted">No maintenance windows scheduled.</p>
            ) : (
              (maintenanceWindowsQuery.data ?? []).map((win) => {
                const ended = new Date(win.ends_at).getTime() <= Date.now();
                return (
                  <div
                    key={win.id}
                    className="flex items-start justify-between gap-3 rounded-lg border border-border p-3"
                  >
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-medium text-text">{win.title}</span>
                        <Badge
                          variant={win.active ? "warning" : ended ? "default" : "secondary"}
                        >
                          {win.active ? "Active" : ended ? "Completed" : "Scheduled"}
                        </Badge>
                        <Badge variant="secondary">
                          {win.monitor_ids && win.monitor_ids.length > 0
                            ? `${win.monitor_ids.length} monitor(s)`
                            : "All monitors"}
                        </Badge>
                      </div>
                      {win.reason && <p className="text-xs text-muted">{win.reason}</p>}
                      <p className="text-xs text-muted">
                        {new Date(win.starts_at).toLocaleString()} →{" "}
                        {new Date(win.ends_at).toLocaleString()}
                      </p>
                    </div>
                    {canEdit && (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        onClick={() => void handleDeleteMaintenanceWindow(win.id)}
                      >
                        Delete
                      </Button>
                    )}
                  </div>
                );
              })
            )}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle>Regression thresholds</CardTitle>
              <CardDescription>
                Customize before/after deployment comparison rules (R1–R4) and minimum sample gates
                for this project.
              </CardDescription>
            </div>
            <Badge variant={project.regression_thresholds?.is_custom ? "warning" : "secondary"}>
              {project.regression_thresholds?.is_custom ? "Custom" : "Platform defaults"}
            </Badge>
          </div>
        </CardHeader>
        <CardContent>
          <form onSubmit={(e) => void handleSaveRegressionThresholds(e)} className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="rt-error-pct">Error rate delta threshold (%)</Label>
                <Input
                  id="rt-error-pct"
                  type="number"
                  step="0.1"
                  min={0.1}
                  max={50}
                  disabled={!isAdmin}
                  value={threshErrorRatePct}
                  onChange={(e) => setThreshErrorRatePct(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="rt-min-failed">Min failed checks (R1)</Label>
                <Input
                  id="rt-min-failed"
                  type="number"
                  step="1"
                  min={1}
                  max={100}
                  disabled={!isAdmin}
                  value={threshMinFailed}
                  onChange={(e) => setThreshMinFailed(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="rt-p95-ratio">p95 latency multiplier (x)</Label>
                <Input
                  id="rt-p95-ratio"
                  type="number"
                  step="0.05"
                  min={1.05}
                  max={5}
                  disabled={!isAdmin}
                  value={threshP95Ratio}
                  onChange={(e) => setThreshP95Ratio(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="rt-p95-diff">p95 minimum delta (ms)</Label>
                <Input
                  id="rt-p95-diff"
                  type="number"
                  step="10"
                  min={10}
                  max={10000}
                  disabled={!isAdmin}
                  value={threshP95MinDiff}
                  onChange={(e) => setThreshP95MinDiff(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="rt-p50-ratio">p50 latency multiplier (x)</Label>
                <Input
                  id="rt-p50-ratio"
                  type="number"
                  step="0.05"
                  min={1.05}
                  max={5}
                  disabled={!isAdmin}
                  value={threshP50Ratio}
                  onChange={(e) => setThreshP50Ratio(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="rt-p50-diff">p50 minimum delta (ms)</Label>
                <Input
                  id="rt-p50-diff"
                  type="number"
                  step="10"
                  min={10}
                  max={10000}
                  disabled={!isAdmin}
                  value={threshP50MinDiff}
                  onChange={(e) => setThreshP50MinDiff(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="rt-5xx-pct">New 5xx share threshold (%)</Label>
                <Input
                  id="rt-5xx-pct"
                  type="number"
                  step="0.5"
                  min={0.5}
                  max={50}
                  disabled={!isAdmin}
                  value={thresh5xxPct}
                  onChange={(e) => setThresh5xxPct(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="rt-min-before">Min before samples</Label>
                <Input
                  id="rt-min-before"
                  type="number"
                  step="1"
                  min={5}
                  max={500}
                  disabled={!isAdmin}
                  value={threshMinBefore}
                  onChange={(e) => setThreshMinBefore(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="rt-min-after-early">Min after samples (early)</Label>
                <Input
                  id="rt-min-after-early"
                  type="number"
                  step="1"
                  min={3}
                  max={200}
                  disabled={!isAdmin}
                  value={threshMinAfterEarly}
                  onChange={(e) => setThreshMinAfterEarly(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="rt-min-after-final">Min after samples (final)</Label>
                <Input
                  id="rt-min-after-final"
                  type="number"
                  step="1"
                  min={5}
                  max={500}
                  disabled={!isAdmin}
                  value={threshMinAfterFinal}
                  onChange={(e) => setThreshMinAfterFinal(e.target.value)}
                />
              </div>
            </div>
            {isAdmin && (
              <div className="flex flex-wrap items-center gap-3">
                <Button type="submit" disabled={savingThresholds}>
                  {savingThresholds && <Spinner />}
                  {savingThresholds ? "Saving…" : "Save thresholds"}
                </Button>
                {project.regression_thresholds?.is_custom && (
                  <Button
                    type="button"
                    variant="outline"
                    disabled={savingThresholds}
                    onClick={() => void handleResetRegressionThresholds()}
                  >
                    Reset to defaults
                  </Button>
                )}
              </div>
            )}
          </form>
        </CardContent>
      </Card>

      {isAdmin && (
        <Card>
          <CardHeader>
            <CardTitle>Deploy tokens</CardTitle>
            <CardDescription>
              Use deploy tokens in CI to push releases to <code>POST /api/v1/ingest/deployments</code>.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <form onSubmit={(e) => void handleCreateToken(e)} className="flex gap-2">
              <Input
                required
                maxLength={80}
                placeholder="GitHub Actions"
                value={tokenName}
                onChange={(e) => setTokenName(e.target.value)}
              />
              <Button type="submit" disabled={creatingToken}>
                {creatingToken && <Spinner />}
                {creatingToken ? "Generating…" : "Generate token"}
              </Button>
            </form>

            {revealedToken && (
              <div className="space-y-2 rounded-lg border border-status-up/40 bg-diff-add-bg p-3">
                <p className="text-xs font-medium text-text">
                  Copy this token now. You will not be able to view it again:
                </p>
                <div className="flex items-center justify-between gap-2">
                  <code className="truncate font-mono text-xs text-text">{revealedToken}</code>
                  <CopyButton value={revealedToken} />
                </div>
              </div>
            )}

            <div className="space-y-2">
              {(tokensQuery.data ?? []).map((tok) => (
                <div
                  key={tok.id}
                  className="flex items-center justify-between gap-3 rounded-lg border border-border p-3"
                >
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium text-text">{tok.name}</span>
                      <Badge variant={tok.revoked_at ? "destructive" : "secondary"}>
                        swd_{tok.token_prefix}_••••
                      </Badge>
                      {tok.revoked_at && <Badge variant="destructive">Revoked</Badge>}
                    </div>
                    <p className="text-xs text-muted">
                      Created <RelativeTime value={tok.created_at} />
                    </p>
                  </div>
                  {!tok.revoked_at && (
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => void handleRevokeToken(tok.id)}
                    >
                      Revoke
                    </Button>
                  )}
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      {isAdmin && (
        <Card className="border-status-down/30">
          <CardHeader>
            <CardTitle className="text-status-down">Danger zone</CardTitle>
            <CardDescription>
              Deleting this project hides its monitors and historical data.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Button type="button" variant="destructive" onClick={() => setDeleteOpen(true)}>
              Delete project
            </Button>
          </CardContent>
        </Card>
      )}

      <TypedConfirmDialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        title="Delete project"
        description="Type the project slug to confirm deletion."
        expectedText={project.slug}
        confirmLabel="Delete project"
        loading={deleting}
        onConfirm={handleDeleteProject}
      />
    </div>
  );
}
