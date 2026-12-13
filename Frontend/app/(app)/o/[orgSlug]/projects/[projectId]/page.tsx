"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Activity, GitBranch, Plus } from "lucide-react";
import { ResponseTimeChart } from "@/components/charts/response-time-chart";
import { UptimeBar } from "@/components/charts/uptime-bar";
import { DeploymentTimeline } from "@/components/deployments/deployment-timeline";
import { DataTable } from "@/components/feedback/data-table";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { OverviewSkeleton } from "@/components/feedback/loading-skeletons";
import { RelativeTime } from "@/components/feedback/relative-time";
import { MetricCard } from "@/components/status/metric-card";
import { StatusBadge } from "@/components/status/status-badge";
import type { MonitorStatusValue } from "@/components/status/status-dot";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useActiveOrg } from "@/hooks/use-active-org";
import { projectDeploymentsQueryOptions } from "@/lib/api/queries/deployments";
import { monitorMetricsQueryOptions, type MonitorRead } from "@/lib/api/queries/monitors";
import {
  projectErrorEventsQueryOptions,
  projectSummaryQueryOptions,
} from "@/lib/api/queries/projects";
import { formatDurationSeconds } from "@/lib/format/duration";
import { formatUptimePct } from "@/lib/format/numbers";
import { can } from "@/lib/permissions";

export default function ProjectOverviewPage() {
  const params = useParams<{ orgSlug: string; projectId: string }>();
  const { org } = useActiveOrg();
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";

  const summaryQuery = useQuery(projectSummaryQueryOptions(params.projectId, tz));
  const errorEventsQuery = useQuery(projectErrorEventsQueryOptions(params.projectId, 10));
  const deploymentsQuery = useQuery(projectDeploymentsQueryOptions(params.projectId, { limit: 5 }));
  const monitors = (summaryQuery.data?.monitors ?? []) as unknown as MonitorRead[];
  const [selectedMonitorId, setSelectedMonitorId] = useState("");
  const activeMonitor =
    monitors.find((m) => m.id === selectedMonitorId) ?? monitors[0] ?? null;
  const activeMonitorId = activeMonitor?.id ?? "";

  const metricsQuery = useQuery({
    ...monitorMetricsQueryOptions(activeMonitorId, "24h"),
    enabled: Boolean(activeMonitorId),
  });

  if (summaryQuery.isLoading) {
    return <OverviewSkeleton />;
  }

  if (summaryQuery.error) {
    return <ErrorState error={summaryQuery.error} onRetry={() => void summaryQuery.refetch()} />;
  }

  const summary = summaryQuery.data;
  if (!summary) return null;

  const canCreate = can(org?.role, "manage_monitors");

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <StatusBadge status={(summary.status as MonitorStatusValue) || "unknown"} />
          <span className="text-sm text-muted">
            Open incidents: {summary.open_incident_count}
          </span>
          {summary.latest_deployment && typeof summary.latest_deployment.id === "string" && (
            <Link
              href={`/o/${params.orgSlug}/projects/${params.projectId}/deployments/${summary.latest_deployment.id}`}
              className="rounded-md border border-border bg-surface px-2.5 py-0.5 text-xs text-muted hover:text-text"
            >
              Latest deploy:{" "}
              <span className="font-mono text-text">
                {typeof summary.latest_deployment.commit_sha === "string"
                  ? summary.latest_deployment.commit_sha.slice(0, 7)
                  : String(summary.latest_deployment.external_id ?? "")}
              </span>{" "}
              ({String(summary.latest_deployment.status ?? "unknown")})
            </Link>
          )}
        </div>
        {canCreate && (
          <Button asChild size="sm">
            <Link href={`/o/${params.orgSlug}/projects/${params.projectId}/monitors/new`}>
              <Plus className="h-4 w-4" />
              <span>Add monitor</span>
            </Link>
          </Button>
        )}
      </div>

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <MetricCard label="Uptime 24 h" value={formatUptimePct(summary.uptime.h24)} icon={Activity} iconColor="green" />
        <MetricCard label="Uptime 7 d" value={formatUptimePct(summary.uptime.d7)} icon={Activity} iconColor="blue" />
        <MetricCard label="Uptime 30 d" value={formatUptimePct(summary.uptime.d30)} icon={Activity} iconColor="purple" />
        <MetricCard label="Monitors" value={monitors.length} icon={Activity} iconColor="gray" />
      </div>

      <Card>
        <CardHeader>
          <CardTitle>90-day uptime</CardTitle>
        </CardHeader>
        <CardContent>
          <UptimeBar days={summary.uptime_days} />
        </CardContent>
      </Card>

      {activeMonitorId && activeMonitor && (
        <Card>
          <CardHeader className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <CardTitle>Response time (24 h — {activeMonitor.name})</CardTitle>
            <div className="flex flex-wrap items-center gap-2">
              {monitors.length > 1 && (
                <select
                  aria-label="Select monitor for response time chart"
                  value={activeMonitorId}
                  onChange={(e) => setSelectedMonitorId(e.target.value)}
                  className="h-8 rounded-lg border border-border-strong bg-surface px-2.5 text-xs text-text"
                >
                  {monitors.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name}
                    </option>
                  ))}
                </select>
              )}
              <Button asChild size="sm" variant="outline">
                <Link
                  href={`/o/${params.orgSlug}/projects/${params.projectId}/monitors/${activeMonitorId}`}
                >
                  Full metrics
                </Link>
              </Button>
            </div>
          </CardHeader>
          <CardContent>
            {metricsQuery.error ? (
              <p className="text-sm text-status-down">Chart data unavailable.</p>
            ) : (
              <ResponseTimeChart
                points={metricsQuery.data?.points ?? []}
                deployments={metricsQuery.data?.deployments ?? []}
                range="24h"
                thresholdMs={activeMonitor.latency_threshold_ms}
              />
            )}
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Monitors</CardTitle>
        </CardHeader>
        <CardContent>
          <DataTable
            rows={monitors}
            rowKey={(row) => row.id}
            columns={[
              {
                key: "name",
                header: "Monitor",
                render: (row) => (
                  <Link
                    href={`/o/${params.orgSlug}/projects/${params.projectId}/monitors/${row.id}`}
                    className="font-medium text-text hover:text-accent hover:underline"
                  >
                    {row.name}
                  </Link>
                ),
              },
              {
                key: "status",
                header: "Status",
                render: (row) => (
                  <StatusBadge
                    status={
                      row.status === "paused"
                        ? "paused"
                        : ((row.current_state as MonitorStatusValue) || "unknown")
                    }
                  />
                ),
              },
              {
                key: "url",
                header: "Target",
                render: (row) => (
                  <span className="font-mono text-xs text-muted">{row.url}</span>
                ),
              },
              {
                key: "interval",
                header: "Interval",
                render: (row) => (
                  <span className="text-xs text-muted">
                    {formatDurationSeconds(row.interval_seconds)}
                  </span>
                ),
              },
            ]}
            empty={
              <EmptyState
                icon={Activity}
                title="No checks yet"
                description="Add an HTTP or API monitor to start tracking uptime and response times."
                action={
                  canCreate ? (
                    <Button asChild size="sm" variant="outline">
                      <Link href={`/o/${params.orgSlug}/projects/${params.projectId}/monitors/new`}>
                        Add monitor
                      </Link>
                    </Button>
                  ) : undefined
                }
              />
            }
          />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Recent application error events</CardTitle>
        </CardHeader>
        <CardContent>
          {(errorEventsQuery.data ?? []).length === 0 ? (
            <p className="text-sm text-muted">
              No ingested error events yet. Send stack traces to{" "}
              <code>POST /api/v1/ingest/error-events</code> using a project deploy token to enrich
              AI root-cause analysis.
            </p>
          ) : (
            <div className="space-y-2.5">
              {(errorEventsQuery.data ?? []).map((ev) => (
                <div
                  key={ev.id}
                  className="rounded-lg border border-border bg-background px-3 py-2.5 text-sm"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant="destructive" className="font-mono text-[11px]">
                        {ev.exception_type}
                      </Badge>
                      <Badge variant="secondary" className="text-[11px]">
                        {ev.environment}
                      </Badge>
                      {ev.request_path && (
                        <code className="text-xs text-muted">{ev.request_path}</code>
                      )}
                    </div>
                    <span className="text-xs text-muted">
                      <RelativeTime value={ev.occurred_at} />
                    </span>
                  </div>
                  <p className="mt-1 truncate text-xs text-text">{ev.message}</p>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between gap-3">
          <CardTitle>Deployments</CardTitle>
          <Button asChild size="sm" variant="ghost">
            <Link href={`/o/${params.orgSlug}/projects/${params.projectId}/deployments`}>
              View all
            </Link>
          </Button>
        </CardHeader>
        <CardContent>
          {(deploymentsQuery.data?.data ?? []).length > 0 ? (
            <DeploymentTimeline
              deployments={deploymentsQuery.data?.data ?? []}
              orgSlug={params.orgSlug}
            />
          ) : (
            <EmptyState
              icon={GitBranch}
              title="No deployments received yet"
              description="Connect a GitHub repository or send deployments from CI to see them here."
              action={
                <Button asChild size="sm" variant="outline">
                  <Link href={`/o/${params.orgSlug}/projects/${params.projectId}/settings`}>
                    Project settings
                  </Link>
                </Button>
              }
            />
          )}
        </CardContent>
      </Card>
    </div>
  );
}
