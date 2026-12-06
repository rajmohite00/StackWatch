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

      <div className="flex flex-wrap items-center gap-3">
        <select
          aria-label="Filter by status"
          value={statusFilter}
          onChange={(e) => {
            setCursor(null);
            setStatusFilter(e.target.value as IncidentStatus | "");
          }}
          className="h-9 rounded-md border border-border-strong bg-surface px-3 text-sm text-text"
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
          className="h-9 rounded-md border border-border-strong bg-surface px-3 text-sm text-text"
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
          className="h-9 rounded-md border border-border-strong bg-surface px-3 text-sm text-text"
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
