"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, FolderGit2, Plus } from "lucide-react";
import { Sparkline } from "@/components/charts/sparkline";
import { DataTable } from "@/components/feedback/data-table";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { OverviewSkeleton } from "@/components/feedback/loading-skeletons";
import { PageHeader } from "@/components/layout/page-header";
import { MetricCard } from "@/components/status/metric-card";
import { StatusBadge } from "@/components/status/status-badge";
import type { MonitorStatusValue } from "@/components/status/status-dot";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useActiveOrg } from "@/hooks/use-active-org";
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
        title="Overview"
        description={`Health summary for ${org.name}`}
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
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <MetricCard
              label="Projects operational"
              value={`${data.kpis.projects_operational}/${data.kpis.projects_total}`}
            />
            <MetricCard label="Open incidents" value={data.kpis.open_incidents} />
            <MetricCard
              label="Avg response (24 h)"
              value={formatDurationMs(data.kpis.avg_response_ms_24h)}
            />
            <MetricCard label="SSL expiring (< 30 d)" value={data.kpis.ssl_expiring_count} />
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

          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle>Open incidents</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="flex items-center gap-2 text-sm text-muted">
                  <CheckCircle2 className="h-4 w-4 text-status-up" />
                  <span>No incidents. All monitors are healthy.</span>
                </div>
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Recent deployments</CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-sm text-muted">
                  No deployments received yet. Connect a repository or configure CI ingest inside a
                  project.
                </p>
              </CardContent>
            </Card>
          </div>
        </>
      ) : null}
    </div>
  );
}
