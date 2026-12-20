"use client";

import { useState } from "react";
import { useParams } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  History,
  Loader2,
  Pencil,
  Play,
  Plus,
  Route,
  Sparkles,
  Trash2,
  XCircle,
} from "lucide-react";
import { toast } from "sonner";
import { FlowBuilderDialog, type FlowDraft } from "@/components/flows/flow-builder-dialog";
import { FlowExecutionPanel } from "@/components/flows/flow-execution-panel";
import { ConfirmDialog } from "@/components/feedback/confirm-dialog";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { RelativeTime } from "@/components/feedback/relative-time";
import { MetricCard } from "@/components/status/metric-card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import {
  deleteUserFlow,
  discoverUserFlows,
  FLOW_INTERVAL_OPTIONS,
  flowDetailQueryOptions,
  flowExecutionsQueryOptions,
  flowKeys,
  flowsListQueryOptions,
  runUserFlow,
  updateUserFlow,
  type FlowDiscoveryResponse,
  type FlowExecutionRead,
  type SuggestedFlowCandidate,
  type UserFlowSummaryRead,
} from "@/lib/api/queries/flows";
import { cn } from "@/lib/utils";

function formatDuration(ms: number | null): string {
  if (ms === null) return "—";
  if (ms < 1000) return `${ms}ms`;
  return `${(ms / 1000).toFixed(1)}s`;
}

function formatInterval(seconds: number): string {
  const match = FLOW_INTERVAL_OPTIONS.find((opt) => opt.value === seconds);
  return match ? match.label.replace("Every ", "") : `${Math.round(seconds / 60)}m`;
}

function FlowStatusBadge({ status }: { status: UserFlowSummaryRead["last_status"] }) {
  if (status === "passed") {
    return (
      <Badge variant="success">
        <CheckCircle2 className="mr-1 h-3 w-3" />
        Passed
      </Badge>
    );
  }
  if (status === "failed" || status === "error") {
    return (
      <Badge variant="destructive">
        <XCircle className="mr-1 h-3 w-3" />
        {status === "error" ? "Error" : "Failed"}
      </Badge>
    );
  }
  if (status === "running" || status === "queued") {
    return (
      <Badge variant="secondary" className="bg-accent-soft text-accent">
        <Loader2 className="mr-1 h-3 w-3 animate-spin" />
        Running
      </Badge>
    );
  }
  return <Badge variant="secondary">Not run yet</Badge>;
}

function HistoryDialog({
  flow,
  open,
  onOpenChange,
}: {
  flow: UserFlowSummaryRead | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const [selected, setSelected] = useState<FlowExecutionRead | null>(null);
  const query = useQuery({
    ...flowExecutionsQueryOptions(flow?.id ?? ""),
    enabled: open && Boolean(flow?.id),
  });

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) setSelected(null);
        onOpenChange(next);
      }}
    >
      <DialogContent className="max-h-[88vh] max-w-3xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Execution History — {flow?.name}</DialogTitle>
          <DialogDescription>
            Inspect past runs, durations, exact failed steps, and diagnostics.
          </DialogDescription>
        </DialogHeader>

        {selected ? (
          <div className="space-y-3">
            <Button variant="outline" size="sm" onClick={() => setSelected(null)}>
              ← Back to history
            </Button>
            <FlowExecutionPanel executionId={selected.id} initialExecution={selected} />
          </div>
        ) : query.isLoading ? (
          <div className="flex items-center gap-2 py-8 text-sm text-muted">
            <Loader2 className="h-4 w-4 animate-spin" />
            Loading history...
          </div>
        ) : query.isError ? (
          <ErrorState error={query.error} onRetry={() => query.refetch()} />
        ) : !query.data || query.data.length === 0 ? (
          <EmptyState
            icon={History}
            title="No executions yet"
            description="Run this flow manually or wait for its scheduled check."
          />
        ) : (
          <div className="divide-y divide-border rounded-lg border border-border">
            {query.data.map((run) => (
              <button
                key={run.id}
                type="button"
                onClick={() => setSelected(run)}
                className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors hover:bg-surface-raised"
              >
                <div className="min-w-0 space-y-0.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <FlowStatusBadge status={run.status} />
                    <span className="text-xs text-muted capitalize">{run.trigger}</span>
                    <span className="text-xs text-subtle">
                      <RelativeTime value={run.created_at} />
                    </span>
                  </div>
                  {run.failed_step_name && (
                    <p className="truncate text-xs text-status-down">
                      Failed at: {run.failed_step_name}
                    </p>
                  )}
                </div>
                <div className="shrink-0 text-right text-xs text-muted tabular-nums">
                  <p>{formatDuration(run.duration_ms)}</p>
                  <p className="text-subtle">
                    {run.completed_steps}/{run.total_steps} steps
                  </p>
                </div>
              </button>
            ))}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

export default function ProjectUserFlowsPage() {
  const params = useParams<{ orgSlug: string; projectId: string }>();
  const projectId = params.projectId;
  const queryClient = useQueryClient();

  const flowsQuery = useQuery(flowsListQueryOptions(projectId));

  const [builderOpen, setBuilderOpen] = useState(false);
  const [editingFlowId, setEditingFlowId] = useState<string | null>(null);
  const [builderDraft, setBuilderDraft] = useState<FlowDraft | null>(null);
  const [discoverOpen, setDiscoverOpen] = useState(false);
  const [discoverUrl, setDiscoverUrl] = useState("https://");
  const [discovering, setDiscovering] = useState(false);
  const [discoveryResult, setDiscoveryResult] = useState<FlowDiscoveryResponse | null>(null);
  const [historyFlow, setHistoryFlow] = useState<UserFlowSummaryRead | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<UserFlowSummaryRead | null>(null);
  const [liveExecution, setLiveExecution] = useState<FlowExecutionRead | null>(null);
  const [runningFlowId, setRunningFlowId] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);

  const editDetailQuery = useQuery({
    ...flowDetailQueryOptions(editingFlowId ?? ""),
    enabled: Boolean(editingFlowId) && builderOpen,
  });

  const refreshList = () => {
    queryClient.invalidateQueries({ queryKey: flowKeys.list(projectId) });
  };

  const handleRunNow = async (flow: UserFlowSummaryRead) => {
    setRunningFlowId(flow.id);
    try {
      const exec = await runUserFlow(flow.id);
      setLiveExecution(exec);
      toast.success(`Started "${flow.name}"`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not start flow run.");
    } finally {
      setRunningFlowId(null);
    }
  };

  const handleToggleSchedule = async (flow: UserFlowSummaryRead, enabled: boolean) => {
    try {
      await updateUserFlow(flow.id, { schedule_enabled: enabled });
      refreshList();
      toast.success(enabled ? "Scheduled monitoring enabled." : "Scheduled monitoring paused.");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not update schedule.");
    }
  };

  const handleDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await deleteUserFlow(deleteTarget.id);
      toast.success(`Deleted "${deleteTarget.name}"`);
      setDeleteTarget(null);
      refreshList();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not delete flow.");
    } finally {
      setDeleting(false);
    }
  };

  const handleDiscover = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = discoverUrl
      .trim()
      .replace(/^(https?:\/\/)+/i, (m) =>
        m.toLowerCase().startsWith("http://") ? "http://" : "https://"
      );
    const finalUrl = /^https?:\/\//i.test(cleaned) ? cleaned : `https://${cleaned}`;
    if (!finalUrl || finalUrl === "https://") {
      toast.error("Please enter a valid website URL to scan.");
      return;
    }
    setDiscovering(true);
    setDiscoveryResult(null);
    try {
      const result = await discoverUserFlows(projectId, finalUrl);
      setDiscoveryResult(result);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not scan website.");
    } finally {
      setDiscovering(false);
    }
  };

  const handleUseSuggestion = (candidate: SuggestedFlowCandidate) => {
    setEditingFlowId(null);
    setBuilderDraft({
      name: candidate.name,
      description: candidate.description,
      base_url: discoveryResult?.base_url || discoverUrl,
      start_path: candidate.start_path,
      secretKeys: candidate.requires_credentials ? ["TEST_EMAIL", "TEST_PASSWORD"] : [],
      steps: candidate.steps.map((s) => ({
        name: s.name,
        step_type: s.step_type,
        selector: s.selector || "",
        value: s.value || "",
        expected_value: s.expected_value || "",
        timeout_ms: 10000,
        config: {},
      })),
    });
    setDiscoverOpen(false);
    setBuilderOpen(true);
  };

  const stats = flowsQuery.data?.stats;
  const flows = flowsQuery.data?.items ?? [];

  return (
    <div className="space-y-6 sw-page-enter">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold tracking-[-0.01em] text-text">
            User Flow Monitoring
          </h2>
          <p className="text-sm text-muted">
            Monitor complete browser journeys like login, search, and contact forms.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            onClick={() => {
              setDiscoveryResult(null);
              setDiscoverOpen(true);
            }}
          >
            <Sparkles className="mr-1.5 h-4 w-4 text-accent" />
            Auto-Detect Flows
          </Button>
          <Button
            onClick={() => {
              setEditingFlowId(null);
              setBuilderDraft(null);
              setBuilderOpen(true);
            }}
          >
            <Plus className="mr-1.5 h-4 w-4" />
            New Flow
          </Button>
        </div>
      </div>

      {/* KPI Summary Cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Total flows"
          value={stats?.total_flows ?? 0}
          loading={flowsQuery.isLoading}
        />
        <MetricCard
          label="Passing"
          value={stats?.passing_flows ?? 0}
          tone="good"
          loading={flowsQuery.isLoading}
        />
        <MetricCard
          label="Failing"
          value={stats?.failing_flows ?? 0}
          tone={(stats?.failing_flows ?? 0) > 0 ? "bad" : "neutral"}
          loading={flowsQuery.isLoading}
        />
        <MetricCard
          label="Active schedules"
          value={stats?.active_flows ?? 0}
          loading={flowsQuery.isLoading}
        />
      </div>

      {/* Flows List */}
      {flowsQuery.isError ? (
        <ErrorState
          error={flowsQuery.error}
          onRetry={() => flowsQuery.refetch()}
        />
      ) : flowsQuery.isLoading ? (
        <Card className="p-6 text-sm text-muted">
          <div className="flex items-center gap-2">
            <Loader2 className="h-4 w-4 animate-spin" />
            Loading user flows...
          </div>
        </Card>
      ) : flows.length === 0 ? (
        <EmptyState
          icon={Route}
          title="No user flows configured"
          description="Create your first multi-step flow to verify critical user journeys stay working after every deploy."
          action={
            <Button
              onClick={() => {
                setEditingFlowId(null);
                setBuilderOpen(true);
              }}
            >
              <Plus className="mr-1.5 h-4 w-4" />
              Create first flow
            </Button>
          }
        />
      ) : (
        <div className="space-y-3">
          {flows.map((flow) => {
            const isRunning = runningFlowId === flow.id;
            return (
              <Card
                key={flow.id}
                className={cn(
                  "flex flex-col gap-4 p-4 sm:flex-row sm:items-center sm:justify-between",
                  (flow.last_status === "failed" || flow.last_status === "error") &&
                    "border-status-down/30"
                )}
              >
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="truncate text-sm font-semibold text-text">{flow.name}</h3>
                    <FlowStatusBadge status={flow.last_status} />
                    <Badge variant="secondary" className="text-xs font-normal text-muted">
                      {flow.step_count} steps
                    </Badge>
                    <Badge variant="secondary" className="text-xs font-normal text-muted">
                      Every {formatInterval(flow.interval_seconds)}
                    </Badge>
                  </div>
                  <p className="truncate font-mono text-xs text-subtle">
                    {flow.base_url}
                    {flow.start_path}
                  </p>
                  <div className="flex flex-wrap items-center gap-3 text-xs text-muted">
                    <span>
                      Last run:{" "}
                      {flow.last_run_at ? <RelativeTime value={flow.last_run_at} /> : "Never"}
                    </span>
                    <span className="tabular-nums">
                      Duration: {formatDuration(flow.last_duration_ms)}
                    </span>
                    {flow.last_failed_step_name && (
                      <span className="text-status-down">
                        Failed step: {flow.last_failed_step_name}
                      </span>
                    )}
                  </div>
                </div>

                <div className="flex shrink-0 flex-wrap items-center gap-2">
                  <label className="mr-1 flex items-center gap-1.5 text-xs text-muted">
                    <Switch
                      checked={flow.schedule_enabled}
                      onCheckedChange={(checked) => handleToggleSchedule(flow, checked)}
                      aria-label="Toggle scheduled monitoring"
                    />
                    <span className="hidden sm:inline">Auto</span>
                  </label>
                  <Button
                    size="sm"
                    onClick={() => handleRunNow(flow)}
                    disabled={isRunning}
                  >
                    {isRunning ? (
                      <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Play className="mr-1.5 h-3.5 w-3.5" />
                    )}
                    {isRunning ? "Starting..." : "Run Now"}
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => setHistoryFlow(flow)}
                    aria-label="View execution history"
                  >
                    <History className="h-3.5 w-3.5" />
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => {
                      setEditingFlowId(flow.id);
                      setBuilderOpen(true);
                    }}
                    aria-label="Edit flow"
                  >
                    <Pencil className="h-3.5 w-3.5" />
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    className="text-status-down hover:bg-status-down-soft"
                    onClick={() => setDeleteTarget(flow)}
                    aria-label="Delete flow"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </Card>
            );
          })}
        </div>
      )}

      {/* Flow Builder Dialog */}
      <FlowBuilderDialog
        open={builderOpen}
        onOpenChange={(next) => {
          setBuilderOpen(next);
          if (!next) {
            setEditingFlowId(null);
            setBuilderDraft(null);
          }
        }}
        projectId={projectId}
        existingFlow={editingFlowId ? editDetailQuery.data ?? null : null}
        initialDraft={!editingFlowId ? builderDraft : null}
        onSaved={refreshList}
      />

      {/* Auto-Detect Flows Dialog */}
      <Dialog open={discoverOpen} onOpenChange={setDiscoverOpen}>
        <DialogContent className="max-h-[88vh] max-w-2xl overflow-y-auto">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-accent" />
              Auto-Detect User Flows
            </DialogTitle>
            <DialogDescription>
              Safely scans your public homepage (read-only — never submits forms or touches
              payments) and suggests ready-to-use flows for your approval.
            </DialogDescription>
          </DialogHeader>

          <form onSubmit={handleDiscover} className="flex flex-wrap gap-2">
            <Input
              value={discoverUrl}
              onChange={(e) => setDiscoverUrl(e.target.value)}
              placeholder="https://your-website.com"
              className="flex-1 min-w-[220px]"
              required
            />
            <Button type="submit" disabled={discovering}>
              {discovering ? (
                <>
                  <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />
                  Scanning...
                </>
              ) : (
                "Scan Website"
              )}
            </Button>
          </form>

          {discoveryResult && (
            <div className="space-y-3 pt-2">
              {discoveryResult.warnings.length > 0 && (
                <div className="rounded-lg border border-status-degraded/30 bg-status-degraded-soft p-3 text-xs text-status-degraded">
                  {discoveryResult.warnings.map((w, i) => (
                    <p key={i}>{w}</p>
                  ))}
                </div>
              )}

              <div className="space-y-2.5">
                {discoveryResult.suggestions.map((sug, i) => (
                  <Card
                    key={i}
                    className="flex flex-col gap-3 p-3.5 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="text-sm font-semibold text-text">{sug.name}</p>
                        <Badge variant="secondary" className="text-[11px] capitalize">
                          {sug.category}
                        </Badge>
                        <Badge variant="secondary" className="text-[11px]">
                          {sug.steps.length} steps
                        </Badge>
                      </div>
                      <p className="text-xs text-muted">{sug.description}</p>
                      {sug.warning && (
                        <p className="text-[11px] text-status-degraded">{sug.warning}</p>
                      )}
                    </div>
                    <Button
                      size="sm"
                      className="shrink-0"
                      onClick={() => handleUseSuggestion(sug)}
                    >
                      Use This Flow
                    </Button>
                  </Card>
                ))}
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>

      {/* Live Execution Progress Dialog */}
      <Dialog
        open={Boolean(liveExecution)}
        onOpenChange={(next) => {
          if (!next) {
            setLiveExecution(null);
            refreshList();
          }
        }}
      >
        <DialogContent className="max-h-[88vh] max-w-2xl overflow-y-auto">
          <DialogHeader>
            <DialogTitle>Live Flow Run — {liveExecution?.flow_name || "User Flow"}</DialogTitle>
            <DialogDescription>
              Real-time step-by-step progress. Polling stops automatically once the run finishes.
            </DialogDescription>
          </DialogHeader>
          {liveExecution && (
            <FlowExecutionPanel
              executionId={liveExecution.id}
              initialExecution={liveExecution}
              onCompleted={() => refreshList()}
            />
          )}
        </DialogContent>
      </Dialog>

      {/* History Dialog */}
      <HistoryDialog
        flow={historyFlow}
        open={Boolean(historyFlow)}
        onOpenChange={(next) => {
          if (!next) setHistoryFlow(null);
        }}
      />

      {/* Delete Confirmation */}
      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(next) => {
          if (!next) setDeleteTarget(null);
        }}
        title={`Delete "${deleteTarget?.name}"?`}
        description="This will stop scheduled checks and remove this user flow from the project."
        confirmLabel={deleting ? "Deleting..." : "Delete flow"}
        destructive
        onConfirm={handleDelete}
      />
    </div>
  );
}
