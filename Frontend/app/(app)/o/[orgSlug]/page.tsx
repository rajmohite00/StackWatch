"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  FolderGit2,
  Plus,
  ShieldAlert,
  ShieldCheck,
  Zap,
} from "lucide-react";
import { Sparkline } from "@/components/charts/sparkline";
import { DataTable } from "@/components/feedback/data-table";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { OverviewSkeleton } from "@/components/feedback/loading-skeletons";
import { RelativeTime } from "@/components/feedback/relative-time";
import { PageHeader } from "@/components/layout/page-header";
import { IncidentStatusBadge } from "@/components/status/incident-status-badge";
import { MetricCard } from "@/components/status/metric-card";
import { SeverityBadge } from "@/components/status/severity-badge";
import { StatusBadge } from "@/components/status/status-badge";
import type { MonitorStatusValue } from "@/components/status/status-dot";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useActiveOrg } from "@/hooks/use-active-org";
import type { IncidentSeverity, IncidentStatus } from "@/lib/api/queries/incidents";
import { formatDurationMs } from "@/lib/format/duration";
import { formatUptimePct } from "@/lib/format/numbers";
import { orgOverviewQueryOptions } from "@/lib/api/queries/projects";
import { can } from "@/lib/permissions";

export default function OrgOverviewPage() {
  const { org, orgSlug } = useActiveOrg();
  const orgId = org?.id ?? "";

  const overviewQuery = useQuery({
    ...orgOverviewQueryOptions(orgId),
    enabled: Boolean(orgId),
  });

  if (!org) return null;

  const canCreate = can(org.role, "manage_monitors");
  const data = overviewQuery.data;

  return (
    <div className="space-y-6">
      <PageHeader
        title={`Hello, ${org.name}`}
        description="Health summary for your workspace"
        actions={
          canCreate ? (
            <Button asChild size="sm">
              <Link href={`/o/${orgSlug}/projects/new`}>
                <Plus className="h-4 w-4" />
                <span>Create project</span>
              </Link>
            </Button>
          ) : undefined
        }
      />

      {overviewQuery.isLoading ? (
        <OverviewSkeleton />
      ) : overviewQuery.error ? (
        <ErrorState error={overviewQuery.error} onRetry={() => void overviewQuery.refetch()} />
      ) : data ? (
        <>
          {/* KPI Cards */}
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <MetricCard
              label="Projects operational"
              value={`${data.kpis.projects_operational}/${data.kpis.projects_total}`}
              icon={FolderGit2}
              iconColor="blue"
            />
            <MetricCard
              label="Open incidents"
              value={data.kpis.open_incidents}
              icon={AlertTriangle}
              iconColor={data.kpis.open_incidents > 0 ? "red" : "green"}
            />
            <MetricCard
              label="Avg response (24 h)"
              value={formatDurationMs(data.kpis.avg_response_ms_24h)}
              icon={Clock}
              iconColor="purple"
            />
            <MetricCard
              label="SSL expiring (< 30 d)"
              value={data.kpis.ssl_expiring_count}
              icon={ShieldCheck}
              iconColor={data.kpis.ssl_expiring_count > 0 ? "amber" : "green"}
            />
          </div>

          {/* Projects table */}
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-text">Monitoring</h2>
              <Link
                href={`/o/${orgSlug}/projects`}
                className="text-xs font-medium text-accent hover:underline"
              >
                See all
              </Link>
            </div>
            <DataTable
              columns={[
                {
                  key: "name",
                  header: "Project",
                  render: (row) => (
                    <Link
                      href={`/o/${orgSlug}/projects/${row.id}`}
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
                    <StatusBadge status={(row.status as MonitorStatusValue) || "unknown"} />
                  ),
                },
                {
                  key: "environment",
                  header: "Environment",
                  render: (row) => <span className="text-muted">{row.environment}</span>,
                },
                {
                  key: "uptime",
                  header: "Uptime 30 d",
                  render: (row) => (
                    <span className="font-mono tabular-nums">{formatUptimePct(row.uptime_30d)}</span>
                  ),
                },
                {
                  key: "p95",
                  header: "p95 (24 h)",
                  render: (row) => (
                    <span className="font-mono tabular-nums">{formatDurationMs(row.p95_24h_ms)}</span>
                  ),
                },
                {
                  key: "sparkline",
                  header: "24 h trend",
                  render: (row) => <Sparkline points={row.sparkline ?? []} />,
                },
              ]}
              rows={data.projects}
              rowKey={(row) => row.id}
              empty={
                <EmptyState
                  icon={FolderGit2}
                  title="No projects yet"
                  description="No projects yet. Create a project and add the URL you want to watch."
                  action={
                    canCreate ? (
                      <Button asChild size="sm">
                        <Link href={`/o/${orgSlug}/projects/new`}>Create project</Link>
                      </Button>
                    ) : undefined
                  }
                />
              }
            />
          </div>

          {/* Latest alerts + Recent deployments & SSL */}
          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-3">
                <CardTitle>Latest alerts</CardTitle>
                <Link
                  href={`/o/${orgSlug}/incidents`}
                  className="text-xs font-medium text-accent hover:underline"
                >
                  See all
                </Link>
              </CardHeader>
              <CardContent>
                {data.open_incidents.length === 0 ? (
                  <div className="flex items-center gap-2.5 rounded-lg bg-status-up-soft px-3 py-2.5 text-sm text-status-up">
                    <CheckCircle2 className="h-4 w-4 shrink-0" />
                    <span className="font-medium">All monitors are healthy.</span>
                  </div>
                ) : (
                  <ul className="space-y-2">
                    {data.open_incidents.map((inc) => {
                      const incId = String(inc.id ?? "");
                      const sev = (inc.severity as IncidentSeverity) || "minor";
                      const st = (inc.status as IncidentStatus) || "open";
                      return (
                        <li
                          key={incId}
                          className="flex items-start justify-between gap-3 rounded-lg border border-border bg-surface-raised p-3 transition-colors hover:bg-background"
                        >
                          <div className="min-w-0 space-y-1.5">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <SeverityBadge severity={sev} />
                              <IncidentStatusBadge status={st} />
                            </div>
                            <Link
                              href={`/o/${orgSlug}/incidents/${incId}`}
                              className="block truncate text-sm font-medium text-text hover:text-accent hover:underline"
                            >
                              {String(inc.title ?? "Incident")}
                            </Link>
                            {typeof inc.project_name === "string" && inc.project_name ? (
                              <p className="text-xs text-muted">{inc.project_name}</p>
                            ) : null}
                          </div>
                          {typeof inc.opened_at === "string" && inc.opened_at ? (
                            <span className="shrink-0 text-xs text-muted">
                              <RelativeTime value={inc.opened_at} />
                            </span>
                          ) : null}
                        </li>
                      );
                    })}
                  </ul>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-3">
                <CardTitle>Recent deployments &amp; SSL alerts</CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">
                {data.recent_deployments.length > 0 ? (
                  <ul className="space-y-2">
                    {data.recent_deployments.slice(0, 5).map((dep) => {
                      const depId = String(dep.id ?? "");
                      const projId = String(dep.project_id ?? "");
                      const depStatus = String(dep.status ?? "pending");
                      return (
                        <li
                          key={depId}
                          className="flex items-center justify-between gap-2 rounded-lg border border-border bg-surface-raised px-3 py-2 text-xs transition-colors hover:bg-background"
                        >
                          <div className="min-w-0 space-y-0.5">
                            <Link
                              href={`/o/${orgSlug}/projects/${projId}/deployments/${depId}`}
                              className="block truncate font-medium text-text hover:underline"
                            >
                              {typeof dep.commit_message === "string" && dep.commit_message
                                ? dep.commit_message
                                : `Deployment ${String(dep.external_id ?? "")}`}
                            </Link>
                            <p className="text-muted">
                              {typeof dep.project_name === "string" && dep.project_name
                                ? `${dep.project_name} • `
                                : ""}
                              {String(dep.environment ?? "production")}
                            </p>
                          </div>
                          <Badge
                            variant={
                              depStatus === "success"
                                ? "success"
                                : depStatus === "failure" || depStatus === "error"
                                  ? "destructive"
                                  : "secondary"
                            }
                          >
                            {depStatus}
                          </Badge>
                        </li>
                      );
                    })}
                  </ul>
                ) : (
                  <div className="flex items-start gap-2.5 rounded-lg bg-surface-raised px-3 py-2.5 text-sm text-muted">
                    <Zap className="mt-0.5 h-4 w-4 shrink-0 text-accent" />
                    <span>
                      No deployments yet. Connect a GitHub repository or push releases with a deploy
                      token.
                    </span>
                  </div>
                )}

                {data.ssl_expiring.length > 0 && (
                  <div className="space-y-2 border-t border-border pt-3">
                    <p className="text-xs font-semibold text-muted">
                      Expiring or invalid SSL certificates
                    </p>
                    <ul className="space-y-2">
                      {data.ssl_expiring.map((cert) => {
                        const monId = String(cert.monitor_id ?? "");
                        const projId = String(cert.project_id ?? "");
                        const valid = Boolean(cert.is_valid);
                        const days =
                          typeof cert.days_remaining === "number" ? cert.days_remaining : null;
                        return (
                          <li
                            key={monId}
                            className="flex items-center justify-between gap-2 rounded-lg border border-border bg-surface-raised px-3 py-2 text-xs"
                          >
                            <div className="flex min-w-0 items-center gap-2">
                              {valid ? (
                                <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-status-degraded" />
                              ) : (
                                <ShieldAlert className="h-3.5 w-3.5 shrink-0 text-status-down" />
                              )}
                              <Link
                                href={`/o/${orgSlug}/projects/${projId}/monitors/${monId}`}
                                className="truncate font-medium text-text hover:underline"
                              >
                                {String(cert.monitor_name ?? cert.hostname ?? "Monitor")}
                              </Link>
                            </div>
                            <Badge variant={valid ? "warning" : "destructive"}>
                              {valid && days !== null ? `${days}d left` : "Invalid"}
                            </Badge>
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                )}
              </CardContent>
            </Card>
          </div>
        </>
      ) : null}
    </div>
  );
}
