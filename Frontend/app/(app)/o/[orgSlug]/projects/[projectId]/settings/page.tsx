"use client";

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
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { useActiveOrg } from "@/hooks/use-active-org";
import { ApiError } from "@/lib/api/errors";
import {
  createDeployToken,
  deleteProject,
  deployTokensQueryOptions,
  projectDetailQueryOptions,
  projectKeys,
  revokeDeployToken,
  updateProject,
} from "@/lib/api/queries/projects";
import { can } from "@/lib/permissions";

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

  const [name, setName] = useState("");
  const [productionUrl, setProductionUrl] = useState("");
  const [environment, setEnvironment] = useState("production");
  const [description, setDescription] = useState("");
  const [aiEnabled, setAiEnabled] = useState(true);
  const [saving, setSaving] = useState(false);

  const [tokenName, setTokenName] = useState("");
  const [creatingToken, setCreatingToken] = useState(false);
  const [revealedToken, setRevealedToken] = useState<string | null>(null);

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
      toast.success("Project updated.");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to update project.");
    } finally {
      setSaving(false);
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
      toast.success("Deploy token revoked.");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to revoke token.");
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
      toast.success("Project deleted.");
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
                {saving ? "Saving…" : "Save changes"}
              </Button>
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
