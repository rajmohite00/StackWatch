"use client";

import Link from "next/link";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, FileSpreadsheet, Plus, Printer } from "lucide-react";
import { toast } from "sonner";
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
import { ApiError } from "@/lib/api/errors";
import { projectsListQueryOptions } from "@/lib/api/queries/projects";
import {
  createProjectReport,
  getReportDownloadUrl,
  projectReportsQueryOptions,
  reportKeys,
  type ReportFormat,
  type ReportRead,
  type ReportType,
} from "@/lib/api/queries/reports";

function defaultDateRange() {
  const end = new Date();
  const start = new Date(end.getTime() - 30 * 24 * 3600 * 1000);
  return {
    start: start.toISOString().slice(0, 10),
    end: end.toISOString().slice(0, 10),
  };
}

function formatBytes(bytes: number | null | undefined): string {
  if (bytes == null) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export default function ReportsPage() {
  const queryClient = useQueryClient();
  const { org } = useActiveOrg();
  const orgId = org?.id ?? "";

  const projectsQuery = useQuery({
    ...projectsListQueryOptions(orgId),
    enabled: Boolean(orgId),
  });
  const projects = projectsQuery.data ?? [];
  const [selectedProjectId, setSelectedProjectId] = useState("");
  const activeProjectId = selectedProjectId || projects[0]?.id || "";

  const defaults = defaultDateRange();
  const [reportType, setReportType] = useState<ReportType>("uptime");
  const [reportFormat, setReportFormat] = useState<ReportFormat>("csv");
  const [rangeStart, setRangeStart] = useState(defaults.start);
  const [rangeEnd, setRangeEnd] = useState(defaults.end);
  const [submitting, setSubmitting] = useState(false);

  const reportsQuery = useQuery({
    ...projectReportsQueryOptions(activeProjectId),
    enabled: Boolean(activeProjectId),
  });

  if (!org) return null;

  async function handleGenerate(e: React.FormEvent) {
    e.preventDefault();
    if (!activeProjectId) return;

    const startDt = new Date(`${rangeStart}T00:00:00Z`);
    const endDt = new Date(`${rangeEnd}T23:59:59Z`);
    if (Number.isNaN(startDt.getTime()) || Number.isNaN(endDt.getTime()) || endDt <= startDt) {
      toast.error("Please select a valid date range where End is after Start");
      return;
    }
    const diffDays = (endDt.getTime() - startDt.getTime()) / (24 * 3600 * 1000);
    if (diffDays > 366) {
      toast.error("Report range cannot exceed 366 days");
      return;
    }

    setSubmitting(true);
    try {
      await createProjectReport(activeProjectId, {
        type: reportType,
        format: reportFormat,
        range_start: startDt.toISOString(),
        range_end: endDt.toISOString(),
      });
      await queryClient.invalidateQueries({ queryKey: reportKeys.projectList(activeProjectId) });
      toast.success("Report generation queued");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to queue report.");
    } finally {
      setSubmitting(false);
    }
  }

  const columns: DataColumn<ReportRead>[] = [
    {
      key: "type",
      header: "Type",
      render: (row) => (
        <div className="flex items-center gap-2">
          <span className="font-medium capitalize text-text">{row.type}</span>
          <Badge variant="secondary" className="uppercase">
            {row.format}
          </Badge>
        </div>
      ),
    },
    {
      key: "range",
      header: "Range",
      render: (row) => (
        <span className="font-mono text-xs text-muted">
          {row.range_start.slice(0, 10)} → {row.range_end.slice(0, 10)}
        </span>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (row) => (
        <Badge
          variant={
            row.status === "completed"
              ? "success"
              : row.status === "failed"
                ? "destructive"
                : "secondary"
          }
        >
          {row.status}
        </Badge>
      ),
    },
    {
      key: "size",
      header: "Size",
      render: (row) => <span className="text-xs text-muted">{formatBytes(row.size_bytes)}</span>,
    },
    {
      key: "created_at",
      header: "Created",
      render: (row) => (
        <span className="text-xs text-muted">
          <RelativeTime value={row.created_at} />
        </span>
      ),
    },
    {
      key: "actions",
      header: "Actions",
      render: (row) => (
        <div className="flex items-center gap-2">
          {row.status === "completed" && !row.expired ? (
            <>
              <a
                href={getReportDownloadUrl(row.id)}
                className="inline-flex items-center gap-1 rounded-md border border-border bg-background px-2.5 py-1 text-xs font-medium text-text hover:bg-surface"
              >
                <Download className="h-3.5 w-3.5" />
                <span>Download</span>
              </a>
              <Link
                href={`/print/reports/${row.id}`}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 rounded-md border border-border bg-background px-2.5 py-1 text-xs font-medium text-text hover:bg-surface"
              >
                <Printer className="h-3.5 w-3.5" />
                <span>Print / PDF</span>
              </Link>
            </>
          ) : (
            <span className="text-xs text-muted">{row.expired ? "Expired" : "Preparing…"}</span>
          )}
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-2xl font-medium tracking-[-0.015em] text-text">Reports and exports</h1>
        <p className="text-sm text-muted">
          Export uptime, incidents, and deployments as CSV, JSON, or PDF (max 366 days; stored for 7 days).
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Generate report</CardTitle>
          <CardDescription>
            CSV exports escape formula prefixes (`=`, `+`, `-`, `@`) automatically.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {projects.length === 0 ? (
            <p className="text-sm text-muted">
              Create a project first to generate uptime, incident, or deployment exports.
            </p>
          ) : (
            <form onSubmit={(e) => void handleGenerate(e)} className="grid gap-4 sm:grid-cols-2 lg:grid-cols-6">
              <div className="space-y-1.5">
                <Label htmlFor="report-project">Project</Label>
                <select
                  id="report-project"
                  value={activeProjectId}
                  onChange={(e) => setSelectedProjectId(e.target.value)}
                  className="flex h-9 w-full rounded-md border border-border bg-surface px-3 text-sm text-text focus:outline-none focus:ring-2 focus:ring-accent"
                >
                  {projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="report-type">Dataset</Label>
                <select
                  id="report-type"
                  value={reportType}
                  onChange={(e) => setReportType(e.target.value as ReportType)}
                  className="flex h-9 w-full rounded-md border border-border bg-surface px-3 text-sm text-text focus:outline-none focus:ring-2 focus:ring-accent"
                >
                  <option value="uptime">Uptime (per monitor / day)</option>
                  <option value="incidents">Incidents</option>
                  <option value="deployments">Deployments</option>
                </select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="report-format">Format</Label>
                <select
                  id="report-format"
                  value={reportFormat}
                  onChange={(e) => setReportFormat(e.target.value as ReportFormat)}
                  className="flex h-9 w-full rounded-md border border-border bg-surface px-3 text-sm text-text focus:outline-none focus:ring-2 focus:ring-accent"
                >
                  <option value="csv">CSV</option>
                  <option value="json">JSON</option>
                  <option value="pdf">PDF (Server-rendered)</option>
                </select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="report-start">From</Label>
                <Input
                  id="report-start"
                  type="date"
                  value={rangeStart}
                  onChange={(e) => setRangeStart(e.target.value)}
                  required
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="report-end">To</Label>
                <Input
                  id="report-end"
                  type="date"
                  value={rangeEnd}
                  onChange={(e) => setRangeEnd(e.target.value)}
                  required
                />
              </div>

              <div className="flex items-end">
                <Button type="submit" disabled={submitting} className="w-full">
                  <Plus className="h-4 w-4" />
                  <span>{submitting ? "Queuing…" : "Generate"}</span>
                </Button>
              </div>
            </form>
          )}
        </CardContent>
      </Card>

      {activeProjectId &&
        (reportsQuery.error ? (
          <ErrorState error={reportsQuery.error} onRetry={() => void reportsQuery.refetch()} />
        ) : (
          <DataTable
            columns={columns}
            rows={reportsQuery.data ?? []}
            loading={reportsQuery.isLoading}
            rowKey={(r) => r.id}
            empty={
              <EmptyState
                icon={FileSpreadsheet}
                title="No reports generated yet"
                description="Generate an uptime, incident, or deployment export above."
              />
            }
          />
        ))}
    </div>
  );
}
