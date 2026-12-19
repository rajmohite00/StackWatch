"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowUpRight,
  CheckCircle2,
  FolderGit2,
  GitCommitHorizontal,
  Plus,
  ShieldAlert,
} from "lucide-react";
import { Sparkline } from "@/components/charts/sparkline";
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
    <div className="space-y-8">
      <PageHeader
        title="Overview"
        description={`Live health of every project in ${org.name}`}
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
        <div className="sw-fade-in space-y-6">
          {/* Key figures */}
          <div className="sw-stagger grid grid-cols-2 gap-3 lg:grid-cols-4">
            <MetricCard
              label="Projects operational"
              value={`${data.kpis.projects_operational}/${data.kpis.projects_total}`}
              tone={
                data.kpis.projects_total === 0
                  ? "neutral"
                  : data.kpis.projects_operational === data.kpis.projects_total
                    ? "good"
                    : "warn"
              }
            />
            <MetricCard
              label="Open incidents"
              value={data.kpis.open_incidents}
              tone={data.kpis.open_incidents > 0 ? "bad" : "good"}
            />
            <MetricCard
              label="Avg response, 24 h"
              value={formatDurationMs(data.kpis.avg_response_ms_24h)}
            />
            <MetricCard
              label="SSL expiring within 30 d"
              value={data.kpis.ssl_expiring_count}
              tone={data.kpis.ssl_expiring_count > 0 ? "warn" : "neutral"}
            />
          </div>

          {/* Projects table */}
          <div className="space-y-3">
            <div className="flex items-baseline justify-between">
              <h2 className="text-[15px] font-medium text-text">Projects</h2>
              <Link
                href={`/o/${orgSlug}/projects`}
                className="inline-flex items-center gap-1 text-[13px] text-muted transition-colors duration-150 hover:text-text"
              >
                All projects
                <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.5} />
              </Link>
            </div>
            {data.projects.length === 0 ? (
              <EmptyState
                icon={FolderGit2}
                title="No projects yet"
                description="Create a project and add the URL you want to watch. Checks start within a minute."
                action={
                  canCreate ? (
                    <Button asChild size="sm">
                      <Link href={`/o/${orgSlug}/projects/new`}>Create project</Link>
                    </Button>
                  ) : undefined
                }
              />
            ) : (
              <div className="sw-stagger grid grid-cols-1 gap-3 md:grid-cols-2">
                {data.projects.map((row) => {
                  const status = (row.status as MonitorStatusValue) || "unknown";
                  return (
                    <Link
                      key={row.id}
                      href={`/o/${orgSlug}/projects/${row.id}`}
                      className="group block rounded-xl border border-border bg-surface p-5 shadow-[var(--shadow-card)] transition-[border-color,background-color] duration-150 hover:border-border-strong"
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div className="flex min-w-0 items-center gap-3">
                          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-surface-raised text-subtle ring-1 ring-border">
                            <FolderGit2 className="h-4 w-4" strokeWidth={1.5} />
                          </div>
                          <div className="min-w-0">
                            <h3 className="flex items-center gap-1 truncate text-sm font-medium text-text">
                              <span className="truncate">{row.name}</span>
                              <ArrowUpRight
                                className="h-3.5 w-3.5 shrink-0 -translate-x-1 text-subtle opacity-0 transition-[opacity,transform] duration-150 group-hover:translate-x-0 group-hover:opacity-100"
                                strokeWidth={1.5}
                              />
                            </h3>
                            <p className="truncate text-xs text-subtle">{row.environment}</p>
                          </div>
                        </div>
                        <StatusBadge status={status} />
                      </div>

                      <div className="mt-5 flex items-end justify-between gap-4">
                        <div className="space-y-1">
                          <p className="text-xs text-subtle">Latency, last 24 h</p>
                          <p className="font-mono text-sm text-text tabular-nums">
                            p95 {formatDurationMs(row.p95_24h_ms)}
                          </p>
                        </div>
                        <Sparkline points={row.sparkline ?? []} status={status} />
                      </div>

                      <div className="mt-4 flex items-center justify-between gap-2 border-t border-border pt-3 text-xs">
                        <span className="text-subtle">Uptime, 30 d</span>
                        <span className="font-mono text-text tabular-nums">
                          {formatUptimePct(row.uptime_30d)}
                        </span>
                      </div>
                    </Link>
                  );
                })}
              </div>
            )}
          </div>

          {/* Latest alerts + Recent deployments & SSL */}
          <div className="grid gap-3 lg:grid-cols-2">
            <Card className="min-w-0 overflow-hidden">
              <CardHeader className="flex flex-row items-baseline justify-between gap-2 pb-3">
                <CardTitle>Open incidents</CardTitle>
                <Link
                  href={`/o/${orgSlug}/incidents`}
                  className="inline-flex items-center gap-1 text-[13px] text-muted transition-colors duration-150 hover:text-text"
                >
                  All incidents
                  <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.5} />
                </Link>
              </CardHeader>
              <CardContent>
                {data.open_incidents.length === 0 ? (
                  <div className="flex items-center gap-2.5 rounded-lg border border-status-up/15 bg-status-up-soft px-3 py-3 text-sm text-text">
                    <CheckCircle2 className="h-4 w-4 shrink-0 text-status-up" strokeWidth={1.75} />
                    <span>All monitors are healthy</span>
                  </div>
                ) : (
                  <ul className="divide-y divide-border">
                    {data.open_incidents.map((inc) => {
                      const incId = String(inc.id ?? "");
                      const sev = (inc.severity as IncidentSeverity) || "minor";
                      const st = (inc.status as IncidentStatus) || "open";
                      return (
                        <li
                          key={incId}
                          className="flex items-start justify-between gap-3 py-3 first:pt-0 last:pb-0"
                        >
                          <div className="min-w-0 space-y-1.5">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <SeverityBadge severity={sev} />
                              <IncidentStatusBadge status={st} />
                            </div>
                            <Link
                              href={`/o/${orgSlug}/incidents/${incId}`}
                              className="block truncate text-sm font-medium text-text transition-colors duration-150 hover:text-accent"
                            >
                              {String(inc.title ?? "Incident")}
                            </Link>
                            {typeof inc.project_name === "string" && inc.project_name ? (
                              <p className="text-xs text-subtle">{inc.project_name}</p>
                            ) : null}
                          </div>
                          {typeof inc.opened_at === "string" && inc.opened_at ? (
                            <span className="shrink-0 font-mono text-xs text-subtle">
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

            <Card className="min-w-0 overflow-hidden">
              <CardHeader className="pb-3">
                <CardTitle>Recent deployments</CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">
                {data.recent_deployments.length > 0 ? (
                  <ul className="divide-y divide-border">
                    {data.recent_deployments.slice(0, 5).map((dep) => {
                      const depId = String(dep.id ?? "");
                      const projId = String(dep.project_id ?? "");
                      const depStatus = String(dep.status ?? "pending");
                      return (
                        <li
                          key={depId}
                          className="flex items-center justify-between gap-3 py-2.5 first:pt-0 last:pb-0"
                        >
                          <GitCommitHorizontal
                            className="h-4 w-4 shrink-0 text-subtle"
                            strokeWidth={1.5}
                          />
                          <div className="min-w-0 flex-1 space-y-0.5">
                            <Link
                              href={`/o/${orgSlug}/projects/${projId}/deployments/${depId}`}
                              className="block truncate text-sm text-text transition-colors duration-150 hover:text-accent"
                            >
                              {typeof dep.commit_message === "string" && dep.commit_message
                                ? dep.commit_message
                                : `Deployment ${String(dep.external_id ?? "")}`}
                            </Link>
                            <p className="text-xs text-subtle">
                              {typeof dep.project_name === "string" && dep.project_name
                                ? `${dep.project_name} · `
                                : ""}
                              {String(dep.environment ?? "production")}
                            </p>
                          </div>
                          <Badge
                            className="capitalize"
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
                  <div className="flex items-start gap-2.5 rounded-lg border border-dashed border-border-strong px-3 py-3 text-sm text-muted">
                    <GitCommitHorizontal className="mt-0.5 h-4 w-4 shrink-0 text-subtle" strokeWidth={1.5} />
                    <span>
                      No deployments yet. Connect a GitHub repository or push releases with a deploy
                      token.
                    </span>
                  </div>
                )}

                {data.ssl_expiring.length > 0 && (
                  <div className="space-y-2 border-t border-border pt-3">
                    <p className="text-xs text-subtle">SSL certificates needing attention</p>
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
                            className="flex items-center justify-between gap-2 rounded-lg border border-border px-3 py-2 text-[13px]"
                          >
                            <div className="flex min-w-0 items-center gap-2">
                              {valid ? (
                                <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-status-degraded" strokeWidth={1.75} />
                              ) : (
                                <ShieldAlert className="h-3.5 w-3.5 shrink-0 text-status-down" strokeWidth={1.75} />
                              )}
                              <Link
                                href={`/o/${orgSlug}/projects/${projId}/monitors/${monId}`}
                                className="truncate text-text transition-colors duration-150 hover:text-accent"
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
        </div>
      ) : null}
    </div>
  );
}
