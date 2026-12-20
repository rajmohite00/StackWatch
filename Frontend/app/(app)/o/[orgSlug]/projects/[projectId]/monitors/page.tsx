"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, Globe, Pause, Play, Plus } from "lucide-react";
import { toast } from "sonner";
import { DataTable } from "@/components/feedback/data-table";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { RelativeTime } from "@/components/feedback/relative-time";
import { BulkMonitorDialog } from "@/components/forms/bulk-monitor-dialog";
import { StatusBadge } from "@/components/status/status-badge";
import type { MonitorStatusValue } from "@/components/status/status-dot";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useActiveOrg } from "@/hooks/use-active-org";
import { ApiError } from "@/lib/api/errors";
import {
  monitorKeys,
  monitorsListQueryOptions,
  pauseMonitor,
  resumeMonitor,
  type MonitorRead,
} from "@/lib/api/queries/monitors";
import { projectDetailQueryOptions } from "@/lib/api/queries/projects";
import { formatDurationSeconds } from "@/lib/format/duration";
import { can } from "@/lib/permissions";

export default function MonitorsListPage() {
  const params = useParams<{ orgSlug: string; projectId: string }>();
  const queryClient = useQueryClient();
  const { org } = useActiveOrg();
  const [bulkOpen, setBulkOpen] = useState(false);
  const monitorsQuery = useQuery(monitorsListQueryOptions(params.projectId));
  const projectQuery = useQuery(projectDetailQueryOptions(params.projectId));

  const canManage = can(org?.role, "manage_monitors");

  async function togglePause(mon: MonitorRead) {
    try {
      if (mon.status === "paused") {
        await resumeMonitor(mon.id);
        toast.success(`Resumed ${mon.name}`);
      } else {
        await pauseMonitor(mon.id);
        toast.success(`Paused ${mon.name}`);
      }
      await queryClient.invalidateQueries({ queryKey: monitorKeys.list(params.projectId) });
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to update monitor state.");
    }
  }

  if (monitorsQuery.error) {
    return <ErrorState error={monitorsQuery.error} onRetry={() => void monitorsQuery.refetch()} />;
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-muted">Scheduled HTTP and API checks for this project.</p>
        {canManage && (
          <div className="flex flex-wrap items-center gap-2">
            <Button type="button" variant="outline" size="sm" onClick={() => setBulkOpen(true)}>
              <Globe className="h-4 w-4" />
              <span>Scan &amp; add multiple</span>
            </Button>
            <Button asChild size="sm">
              <Link href={`/o/${params.orgSlug}/projects/${params.projectId}/monitors/new`}>
                <Plus className="h-4 w-4" />
                <span>Add monitor</span>
              </Link>
            </Button>
          </div>
        )}
      </div>

      {/* Mobile card layout */}
      <div className="space-y-2.5 md:hidden">
        {monitorsQuery.isLoading ? (
          <div className="rounded-xl border border-border bg-surface p-4 text-sm text-muted">
            Loading monitors…
          </div>
        ) : (monitorsQuery.data ?? []).length === 0 ? (
          <EmptyState
            icon={Activity}
            title="No monitors configured"
            description="Create an HTTP or API monitor to start checking this project automatically."
            action={
              canManage ? (
                <div className="flex flex-wrap justify-center gap-2">
                  <Button type="button" variant="outline" size="sm" onClick={() => setBulkOpen(true)}>
                    Scan &amp; add multiple
                  </Button>
                  <Button asChild size="sm">
                    <Link href={`/o/${params.orgSlug}/projects/${params.projectId}/monitors/new`}>
                      Add monitor
                    </Link>
                  </Button>
                </div>
              ) : undefined
            }
          />
        ) : (
          (monitorsQuery.data ?? []).map((row) => (
            <div
              key={row.id}
              className="space-y-2.5 rounded-xl border border-border bg-surface p-4"
            >
              <div className="flex items-start justify-between gap-2">
                <Link
                  href={`/o/${params.orgSlug}/projects/${params.projectId}/monitors/${row.id}`}
                  className="min-w-0 break-words text-sm font-medium text-text hover:text-accent hover:underline"
                >
                  {row.name}
                </Link>
                <StatusBadge
                  status={
                    row.status === "paused"
                      ? "paused"
                      : ((row.current_state as MonitorStatusValue) || "unknown")
                  }
                />
              </div>
              <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
                <Badge variant="secondary">
                  {row.type.toUpperCase()} · {row.method}
                </Badge>
                <span>{formatDurationSeconds(row.interval_seconds)}</span>
                <span>
                  {row.last_checked_at ? (
                    <RelativeTime value={row.last_checked_at} />
                  ) : (
                    "Pending"
                  )}
                </span>
              </div>
              {canManage && (
                <div className="border-t border-border pt-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    className="w-full"
                    onClick={() => void togglePause(row)}
                  >
                    {row.status === "paused" ? (
                      <>
                        <Play className="h-3.5 w-3.5" />
                        <span>Resume</span>
                      </>
                    ) : (
                      <>
                        <Pause className="h-3.5 w-3.5" />
                        <span>Pause</span>
                      </>
                    )}
                  </Button>
                </div>
              )}
            </div>
          ))
        )}
      </div>

      {/* Desktop table layout (unchanged) */}
      <div className="hidden md:block">
        <DataTable
        loading={monitorsQuery.isLoading}
        rows={monitorsQuery.data ?? []}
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
            key: "type",
            header: "Type",
            render: (row) => (
              <Badge variant="secondary">
                {row.type.toUpperCase()} · {row.method}
              </Badge>
            ),
          },
          {
            key: "interval",
            header: "Interval",
            render: (row) => (
              <span className="text-xs text-muted">{formatDurationSeconds(row.interval_seconds)}</span>
            ),
          },
          {
            key: "last",
            header: "Last checked",
            render: (row) =>
              row.last_checked_at ? (
                <span className="text-xs text-muted">
                  <RelativeTime value={row.last_checked_at} />
                </span>
              ) : (
                <span className="text-xs text-muted">Pending</span>
              ),
          },
          {
            key: "actions",
            header: "",
            className: "text-right",
            render: (row) =>
              canManage ? (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => void togglePause(row)}
                >
                  {row.status === "paused" ? (
                    <>
                      <Play className="h-3.5 w-3.5" />
                      <span>Resume</span>
                    </>
                  ) : (
                    <>
                      <Pause className="h-3.5 w-3.5" />
                      <span>Pause</span>
                    </>
                  )}
                </Button>
              ) : null,
          },
        ]}
        empty={
          <EmptyState
            icon={Activity}
            title="No monitors configured"
            description="Create an HTTP or API monitor to start checking this project automatically."
            action={
              canManage ? (
                <div className="flex flex-wrap justify-center gap-2">
                  <Button type="button" variant="outline" size="sm" onClick={() => setBulkOpen(true)}>
                    Scan &amp; add multiple
                  </Button>
                  <Button asChild size="sm">
                    <Link href={`/o/${params.orgSlug}/projects/${params.projectId}/monitors/new`}>
                      Add monitor
                    </Link>
                  </Button>
                </div>
              ) : undefined
            }
          />
        }
        />
      </div>

      <BulkMonitorDialog
        projectId={params.projectId}
        defaultUrl={projectQuery.data?.production_url}
        open={bulkOpen}
        onOpenChange={setBulkOpen}
      />
    </div>
  );
}
