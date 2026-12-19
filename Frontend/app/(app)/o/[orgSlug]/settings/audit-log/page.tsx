"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Filter, RotateCcw, Shield } from "lucide-react";
import { DataTable, type DataColumn } from "@/components/feedback/data-table";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { RelativeTime } from "@/components/feedback/relative-time";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useActiveOrg } from "@/hooks/use-active-org";
import { auditLogsQueryOptions, type AuditLogRead } from "@/lib/api/queries/audit";
import { orgMembersQueryOptions } from "@/lib/api/queries/organizations";
import { can } from "@/lib/permissions";

export default function AuditLogSettingsPage() {
  const { org } = useActiveOrg();
  const orgId = org?.id ?? "";
  const canView = can(org?.role, "view_audit_log");

  const [actionFilter, setActionFilter] = useState("");
  const [actorFilter, setActorFilter] = useState("");
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");
  const [cursor, setCursor] = useState<string | null>(null);

  const membersQuery = useQuery({
    ...orgMembersQueryOptions(orgId),
    enabled: Boolean(orgId) && canView,
  });

  const logsQuery = useQuery({
    ...auditLogsQueryOptions(orgId, {
      action: actionFilter.trim() || undefined,
      actor_user_id: actorFilter || undefined,
      from: fromDate ? new Date(`${fromDate}T00:00:00Z`).toISOString() : undefined,
      to: toDate ? new Date(`${toDate}T23:59:59Z`).toISOString() : undefined,
      cursor,
      limit: 25,
    }),
    enabled: Boolean(orgId) && canView,
  });

  if (!org) return null;

  if (!canView) {
    return (
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-lg">
            <Shield className="h-5 w-5 text-muted" />
            <span>Audit log</span>
          </CardTitle>
          <CardDescription>
            Only organization owners and admins can inspect security and configuration audit events.
          </CardDescription>
        </CardHeader>
      </Card>
    );
  }

  const members = membersQuery.data ?? [];
  const rows = logsQuery.data?.data ?? [];
  const nextCursor = logsQuery.data?.next_cursor ?? null;

  const columns: DataColumn<AuditLogRead>[] = [
    {
      key: "created_at",
      header: "Timestamp",
      render: (row) => (
        <span className="whitespace-nowrap text-xs text-muted">
          <RelativeTime value={row.created_at} />
        </span>
      ),
    },
    {
      key: "action",
      header: "Action",
      render: (row) => <Badge variant="secondary">{row.action}</Badge>,
    },
    {
      key: "actor",
      header: "Actor",
      render: (row) => (
        <div className="text-xs">
          <p className="font-medium text-text">
            {row.actor.user?.full_name ?? row.actor.type}
          </p>
          <p className="text-muted">
            {row.actor.user?.email ?? `type: ${row.actor.type}`}
          </p>
        </div>
      ),
    },
    {
      key: "target",
      header: "Target",
      render: (row) => (
        <span className="font-mono text-xs text-muted">
          {row.target_type ? `${row.target_type}:${row.target_id ?? "—"}` : "—"}
        </span>
      ),
    },
    {
      key: "ip_address",
      header: "IP",
      render: (row) => <span className="font-mono text-xs text-muted">{row.ip_address ?? "—"}</span>,
    },
    {
      key: "metadata",
      header: "Metadata",
      render: (row) => {
        const metaStr = JSON.stringify(row.metadata ?? {});
        return (
          <code className="block max-w-xs truncate rounded bg-background px-2 py-1 font-mono text-[11px] text-muted">
            {metaStr === "{}" ? "—" : metaStr}
          </code>
        );
      },
    },
  ];

  function resetFilters() {
    setActionFilter("");
    setActorFilter("");
    setFromDate("");
    setToDate("");
    setCursor(null);
  }

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-2xl font-medium tracking-[-0.015em] text-text">Audit log</h1>
        <p className="text-sm text-muted">
          Append-only record of security-relevant actions across {org.name} (retained for 1 year).
        </p>
      </div>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="flex items-center gap-2 text-base">
            <Filter className="h-4 w-4 text-accent" />
            <span>Filter events</span>
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <div className="space-y-1.5">
              <Label htmlFor="audit-action">Action</Label>
              <Input
                id="audit-action"
                value={actionFilter}
                onChange={(e) => {
                  setActionFilter(e.target.value);
                  setCursor(null);
                }}
                placeholder="e.g. pull_request.created"
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="audit-actor">Actor</Label>
              <select
                id="audit-actor"
                value={actorFilter}
                onChange={(e) => {
                  setActorFilter(e.target.value);
                  setCursor(null);
                }}
                className="flex h-9 w-full rounded-md border border-border bg-surface px-3 text-sm text-text focus:outline-none focus:ring-2 focus:ring-accent"
              >
                <option value="">All actors</option>
                {members.map((m) => (
                  <option key={m.user.id} value={m.user.id}>
                    {m.user.full_name} ({m.user.email})
                  </option>
                ))}
              </select>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="audit-from">From</Label>
              <Input
                id="audit-from"
                type="date"
                value={fromDate}
                onChange={(e) => {
                  setFromDate(e.target.value);
                  setCursor(null);
                }}
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="audit-to">To</Label>
              <Input
                id="audit-to"
                type="date"
                value={toDate}
                onChange={(e) => {
                  setToDate(e.target.value);
                  setCursor(null);
                }}
              />
            </div>

            <div className="flex items-end">
              <Button type="button" variant="outline" onClick={resetFilters} className="w-full">
                <RotateCcw className="h-4 w-4" />
                <span>Reset</span>
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>

      {logsQuery.error ? (
        <ErrorState error={logsQuery.error} onRetry={() => void logsQuery.refetch()} />
      ) : (
        <div className="space-y-4">
          <DataTable
            columns={columns}
            rows={rows}
            loading={logsQuery.isLoading}
            rowKey={(r) => String(r.id)}
            empty={
              <EmptyState
                icon={Shield}
                title="No matching audit events"
                description="No security or configuration actions match your current filter."
              />
            }
          />
          {nextCursor && (
            <div className="flex justify-center">
              <Button
                type="button"
                variant="outline"
                onClick={() => setCursor(nextCursor)}
                disabled={logsQuery.isFetching}
              >
                Load older entries
              </Button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
