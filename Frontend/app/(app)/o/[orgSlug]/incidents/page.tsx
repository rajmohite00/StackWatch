"use client";

import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2 } from "lucide-react";
import { DataTable } from "@/components/feedback/data-table";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { RelativeTime } from "@/components/feedback/relative-time";
import { PageHeader } from "@/components/layout/page-header";
import { IncidentStatusBadge } from "@/components/status/incident-status-badge";
import { SeverityBadge } from "@/components/status/severity-badge";
import { Button } from "@/components/ui/button";
import { useActiveOrg } from "@/hooks/use-active-org";
import {
  orgIncidentsQueryOptions,
  type IncidentSeverity,
  type IncidentStatus,
} from "@/lib/api/queries/incidents";
import { projectsListQueryOptions } from "@/lib/api/queries/projects";

export default function IncidentsPage() {
  const { org, orgSlug } = useActiveOrg();
  const orgId = org?.id ?? "";

  const [statusFilter, setStatusFilter] = useState<IncidentStatus | "">("");
  const [severityFilter, setSeverityFilter] = useState<IncidentSeverity | "">("");
  const [projectFilter, setProjectFilter] = useState<string>("");
  const [cursor, setCursor] = useState<string | null>(null);

  const projectsQuery = useQuery({
    ...projectsListQueryOptions(orgId),
    enabled: Boolean(orgId),
  });

  const incidentsQuery = useQuery({
    ...orgIncidentsQueryOptions(orgId, {
      status: statusFilter,
      severity: severityFilter,
      projectId: projectFilter,
      cursor,
      limit: 25,
    }),
    enabled: Boolean(orgId),
  });

  if (!org) return null;

  const incidents = incidentsQuery.data?.data ?? [];
  const nextCursor = incidentsQuery.data?.next_cursor ?? null;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Incidents"
        description="Track outages, latency regressions, and SSL certificate alerts."
      />

      <div className="grid grid-cols-1 gap-2 sm:flex sm:flex-wrap sm:items-center sm:gap-3">
        <select
          aria-label="Filter by status"
          value={statusFilter}
          onChange={(e) => {
            setCursor(null);
            setStatusFilter(e.target.value as IncidentStatus | "");
          }}
          className="h-9 w-full rounded-md border border-border-strong bg-surface px-3 text-sm text-text sm:w-auto"
        >
          <option value="">All statuses</option>
          <option value="open">Open</option>
          <option value="acknowledged">Acknowledged</option>
          <option value="resolved">Resolved</option>
        </select>

        <select
          aria-label="Filter by severity"
          value={severityFilter}
          onChange={(e) => {
            setCursor(null);
            setSeverityFilter(e.target.value as IncidentSeverity | "");
          }}
          className="h-9 w-full rounded-md border border-border-strong bg-surface px-3 text-sm text-text sm:w-auto"
        >
          <option value="">All severities</option>
          <option value="critical">Critical</option>
          <option value="major">Major</option>
          <option value="minor">Minor</option>
        </select>

        <select
          aria-label="Filter by project"
          value={projectFilter}
          onChange={(e) => {
            setCursor(null);
            setProjectFilter(e.target.value);
          }}
          className="h-9 w-full rounded-md border border-border-strong bg-surface px-3 text-sm text-text sm:w-auto"
        >
          <option value="">All projects</option>
          {(projectsQuery.data ?? []).map((proj) => (
            <option key={proj.id} value={proj.id}>
              {proj.name}
            </option>
          ))}
        </select>
      </div>

      {incidentsQuery.error ? (
        <ErrorState error={incidentsQuery.error} onRetry={() => void incidentsQuery.refetch()} />
      ) : (
        <>
          {/* Mobile card layout (avoids horizontal table scrolling on phones) */}
          <div className="space-y-2.5 md:hidden">
            {incidentsQuery.isLoading ? (
              <div className="rounded-xl border border-border bg-surface p-4 text-sm text-muted">
                Loading incidents…
              </div>
            ) : incidents.length === 0 ? (
              <EmptyState
                icon={CheckCircle2}
                title="No incidents"
                description="No incidents. All monitors are healthy."
              />
            ) : (
              incidents.map((row) => (
                <Link
                  key={row.id}
                  href={`/o/${orgSlug}/incidents/${row.id}`}
                  className="block space-y-2 rounded-xl border border-border bg-surface p-4 transition-colors hover:bg-surface-raised/60"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <SeverityBadge severity={row.severity} />
                    <IncidentStatusBadge status={row.status} />
                  </div>
                  <div className="min-w-0 space-y-0.5">
                    <p className="break-words text-sm font-medium text-text">{row.title}</p>
                    {row.summary && (
                      <p className="line-clamp-2 break-words text-xs text-muted">{row.summary}</p>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-2 text-xs text-muted">
                    <span className="truncate">
                      {row.project_name ?? row.project_id}
                      {row.monitor_name ? ` · ${row.monitor_name}` : ""}
                    </span>
                    <span className="shrink-0">
                      <RelativeTime value={row.opened_at} />
                    </span>
                  </div>
                </Link>
              ))
            )}
          </div>

          {/* Desktop table layout (unchanged) */}
          <div className="hidden md:block">
            <DataTable
            loading={incidentsQuery.isLoading}
            rows={incidents}
            rowKey={(row) => row.id}
            columns={[
              {
                key: "severity",
                header: "Severity",
                render: (row) => <SeverityBadge severity={row.severity} />,
              },
              {
                key: "title",
                header: "Incident",
                render: (row) => (
                  <div className="space-y-0.5">
                    <Link
                      href={`/o/${orgSlug}/incidents/${row.id}`}
                      className="font-medium text-text hover:text-accent hover:underline"
                    >
                      {row.title}
                    </Link>
                    {row.summary && (
                      <p className="line-clamp-1 text-xs text-muted">{row.summary}</p>
                    )}
                  </div>
                ),
              },
              {
                key: "project",
                header: "Project / Monitor",
                render: (row) => (
                  <div className="text-xs">
                    <Link
                      href={`/o/${orgSlug}/projects/${row.project_id}`}
                      className="font-medium text-text hover:underline"
                    >
                      {row.project_name ?? row.project_id}
                    </Link>
                    {row.monitor_name && (
                      <p className="text-muted">{row.monitor_name}</p>
                    )}
                  </div>
                ),
              },
              {
                key: "status",
                header: "Status",
                render: (row) => <IncidentStatusBadge status={row.status} />,
              },
              {
                key: "opened",
                header: "Opened",
                render: (row) => (
                  <span className="text-xs text-muted">
                    <RelativeTime value={row.opened_at} />
                  </span>
                ),
              },
            ]}
            empty={
              <EmptyState
                icon={CheckCircle2}
                title="No incidents"
                description="No incidents. All monitors are healthy."
              />
            }
            />
          </div>

          {nextCursor && (
            <div className="flex justify-end">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setCursor(nextCursor)}
              >
                Load older incidents
              </Button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
