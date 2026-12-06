"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { Activity, GitBranch } from "lucide-react";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { OverviewSkeleton } from "@/components/feedback/loading-skeletons";
import { MetricCard } from "@/components/status/metric-card";
import { StatusBadge } from "@/components/status/status-badge";
import type { MonitorStatusValue } from "@/components/status/status-dot";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useActiveOrg } from "@/hooks/use-active-org";
import { projectSummaryQueryOptions } from "@/lib/api/queries/projects";
import { formatUptimePct } from "@/lib/format/numbers";
import { can } from "@/lib/permissions";

export default function ProjectOverviewPage() {
  const params = useParams<{ orgSlug: string; projectId: string }>();
  const { org } = useActiveOrg();
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";

  const summaryQuery = useQuery(projectSummaryQueryOptions(params.projectId, tz));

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
      <div className="flex items-center gap-3">
        <StatusBadge status={(summary.status as MonitorStatusValue) || "unknown"} />
        <span className="text-sm text-muted">
          Open incidents: {summary.open_incident_count}
        </span>
      </div>

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <MetricCard label="Uptime 24 h" value={formatUptimePct(summary.uptime.h24)} />
        <MetricCard label="Uptime 7 d" value={formatUptimePct(summary.uptime.d7)} />
        <MetricCard label="Uptime 30 d" value={formatUptimePct(summary.uptime.d30)} />
        <MetricCard label="Monitors" value={summary.monitors.length} />
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Monitors</CardTitle>
        </CardHeader>
        <CardContent>
          <EmptyState
            icon={Activity}
            title="No checks yet"
            description="Add an HTTP or API monitor in Phase 3 to start tracking uptime and response times."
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
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Deployments</CardTitle>
        </CardHeader>
        <CardContent>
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
        </CardContent>
      </Card>
    </div>
  );
}
