"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, Pause, Pencil, Play, ShieldCheck, ShieldAlert, Timer, Clock, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { ResponseTimeChart } from "@/components/charts/response-time-chart";
import { ConfirmDialog } from "@/components/feedback/confirm-dialog";
import { DataTable } from "@/components/feedback/data-table";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { RelativeTime } from "@/components/feedback/relative-time";
import { MetricCard } from "@/components/status/metric-card";
import { StatusBadge } from "@/components/status/status-badge";
import type { MonitorStatusValue } from "@/components/status/status-dot";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useActiveOrg } from "@/hooks/use-active-org";
import { ApiError } from "@/lib/api/errors";
import {
  deleteMonitor,
  monitorChecksQueryOptions,
  monitorDetailQueryOptions,
  monitorKeys,
  monitorMetricsQueryOptions,
  monitorRegionsQueryOptions,
  monitorSslQueryOptions,
  pauseMonitor,
  resumeMonitor,
  type MetricsRange,
} from "@/lib/api/queries/monitors";
import { formatDurationMs, formatDurationSeconds } from "@/lib/format/duration";
import { formatUptimePct } from "@/lib/format/numbers";
import { can } from "@/lib/permissions";

const RANGES: MetricsRange[] = ["24h", "7d", "30d", "90d"];

export default function MonitorDetailPage() {
  const params = useParams<{ orgSlug: string; projectId: string; monitorId: string }>();
  const router = useRouter();
  const queryClient = useQueryClient();
  const { org } = useActiveOrg();

  const [range, setRange] = useState<MetricsRange>("24h");
  const [regionFilter, setRegionFilter] = useState<string>("");
  const [successFilter, setSuccessFilter] = useState<boolean | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const monitorQuery = useQuery(monitorDetailQueryOptions(params.monitorId));
  const metricsQuery = useQuery(
    monitorMetricsQueryOptions(params.monitorId, range, regionFilter || null)
  );
  const regionsQuery = useQuery(monitorRegionsQueryOptions(params.monitorId));
  const sslQuery = useQuery({
    ...monitorSslQueryOptions(params.monitorId),
    enabled: Boolean(monitorQuery.data?.url.toLowerCase().startsWith("https://")),
  });
  const checksQuery = useQuery(
    monitorChecksQueryOptions(params.monitorId, {
      success: successFilter,
      region: regionFilter || null,
      cursor,
    })
  );

  if (monitorQuery.isLoading) {
    return <Skeleton className="h-72 w-full" />;
  }
  if (monitorQuery.error) {
    return <ErrorState error={monitorQuery.error} onRetry={() => void monitorQuery.refetch()} />;
  }

  const monitor = monitorQuery.data;
  if (!monitor) return null;

  const canManage = can(org?.role, "manage_monitors");
  const effectiveStatus: MonitorStatusValue =
    monitor.status === "paused"
      ? "paused"
      : ((monitor.current_state as MonitorStatusValue) || "unknown");

  async function handleTogglePause() {
    if (!monitor) return;
    try {
      if (monitor.status === "paused") {
        await resumeMonitor(monitor.id);
        toast.success("Monitor resumed.");
      } else {
        await pauseMonitor(monitor.id);
        toast.success("Monitor paused.");
      }
      await queryClient.invalidateQueries({ queryKey: monitorKeys.detail(monitor.id) });
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Action failed.");
    }
  }

  async function handleDelete() {
    if (!monitor) return;
    setDeleting(true);
    try {
      await deleteMonitor(monitor.id);
      await queryClient.invalidateQueries({ queryKey: monitorKeys.list(params.projectId) });
      toast.success("Monitor deleted.");
      setDeleteOpen(false);
      router.push(`/o/${params.orgSlug}/projects/${params.projectId}/monitors`);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Delete failed.");
    } finally {
      setDeleting(false);
    }
  }

  const latestP95 =
    metricsQuery.data?.points
      .map((p) => p.p95_ms)
      .filter((v): v is number => v !== null && v !== undefined)
      .slice(-1)[0] ?? null;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <div className="flex items-center gap-2.5">
            <h2 className="text-lg font-semibold text-text">{monitor.name}</h2>
            <StatusBadge status={effectiveStatus} />
          </div>
          <p className="font-mono text-xs text-muted">
            {monitor.method} {monitor.url}
          </p>
        </div>

        {canManage && (
          <div className="flex items-center gap-2">
            <Button type="button" variant="outline" size="sm" onClick={() => void handleTogglePause()}>
              {monitor.status === "paused" ? (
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
            <Button asChild variant="outline" size="sm">
              <Link
                href={`/o/${params.orgSlug}/projects/${params.projectId}/monitors/${monitor.id}/edit`}
              >
                <Pencil className="h-3.5 w-3.5" />
                <span>Edit</span>
              </Link>
            </Button>
            <Button
              type="button"
              variant="destructive"
              size="sm"
              onClick={() => setDeleteOpen(true)}
            >
              <Trash2 className="h-3.5 w-3.5" />
              <span>Delete</span>
            </Button>
          </div>
        )}
      </div>

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <MetricCard
          label={`Uptime (${range})`}
          value={formatUptimePct(metricsQuery.data?.uptime_pct)}
          loading={metricsQuery.isLoading}
          icon={Activity}
          iconColor="green"
        />
        <MetricCard
          label="Latest p95"
          value={formatDurationMs(latestP95)}
          loading={metricsQuery.isLoading}
          icon={Clock}
          iconColor="blue"
        />
        <MetricCard
          label="Interval"
          value={formatDurationSeconds(monitor.interval_seconds)}
          icon={Timer}
          iconColor="purple"
        />
        <MetricCard label="Timeout" value={formatDurationMs(monitor.timeout_ms)} icon={ShieldCheck} iconColor="gray" />
      </div>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between space-y-0">
          <CardTitle>Response time</CardTitle>
          <div className="flex gap-1">
            {RANGES.map((r) => (
              <Button
                key={r}
                type="button"
                size="sm"
                variant={range === r ? "default" : "outline"}
                onClick={() => setRange(r)}
              >
                {r}
              </Button>
            ))}
          </div>
        </CardHeader>
        <CardContent>
          {metricsQuery.error ? (
            <p className="text-sm text-status-down">Chart data unavailable.</p>
          ) : metricsQuery.isLoading ? (
            <Skeleton className="h-[260px] w-full" />
          ) : (
            <ResponseTimeChart
              points={metricsQuery.data?.points ?? []}
              deployments={metricsQuery.data?.deployments ?? []}
              range={range}
              thresholdMs={monitor.latency_threshold_ms}
            />
          )}
        </CardContent>
      </Card>

      {monitor.url.toLowerCase().startsWith("https://") && (
        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0">
            <CardTitle className="flex items-center gap-2">
              {sslQuery.data?.is_valid === false ? (
                <ShieldAlert className="h-4 w-4 text-status-down" />
              ) : (
                <ShieldCheck className="h-4 w-4 text-status-up" />
              )}
              <span>TLS / SSL certificate</span>
            </CardTitle>
            {sslQuery.data && (
              <Badge
                variant={
                  !sslQuery.data.is_valid
                    ? "destructive"
                    : (sslQuery.data.days_remaining ?? 999) <= 14
                      ? "warning"
                      : "success"
                }
              >
                {!sslQuery.data.is_valid
                  ? "Invalid"
                  : sslQuery.data.days_remaining !== null && sslQuery.data.days_remaining !== undefined
                    ? `${sslQuery.data.days_remaining}d remaining`
                    : "Valid"}
              </Badge>
            )}
          </CardHeader>
          <CardContent>
            {sslQuery.isLoading ? (
              <Skeleton className="h-20 w-full" />
            ) : sslQuery.error ? (
              <p className="text-sm text-status-down">Unable to load SSL certificate status.</p>
            ) : !sslQuery.data ? (
              <p className="text-sm text-muted">
                No TLS certificate check recorded yet. Checks run automatically every hour.
              </p>
            ) : (
              <div className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
                <div>
                  <p className="text-xs text-muted">Hostname</p>
                  <p className="font-mono text-xs text-text">{sslQuery.data.hostname}</p>
                </div>
                <div>
                  <p className="text-xs text-muted">Issuer</p>
                  <p className="truncate text-xs text-text">{sslQuery.data.issuer ?? "—"}</p>
                </div>
                <div>
                  <p className="text-xs text-muted">Subject</p>
                  <p className="truncate text-xs text-text">{sslQuery.data.subject ?? "—"}</p>
                </div>
                <div>
                  <p className="text-xs text-muted">Expires</p>
                  <p className="text-xs text-text">
                    {sslQuery.data.not_after ? (
                      <RelativeTime value={sslQuery.data.not_after} />
                    ) : (
                      "—"
                    )}
                  </p>
                </div>
                <div>
                  <p className="text-xs text-muted">Serial number</p>
                  <p className="truncate font-mono text-xs text-text">
                    {sslQuery.data.serial_number ?? "—"}
                  </p>
                </div>
                <div>
                  <p className="text-xs text-muted">Last inspected</p>
                  <p className="text-xs text-text">
                    <RelativeTime value={sslQuery.data.checked_at} />
                  </p>
                </div>
                {sslQuery.data.san && sslQuery.data.san.length > 0 && (
                  <div className="sm:col-span-2 lg:col-span-3">
                    <p className="text-xs text-muted">Subject Alternative Names</p>
                    <p className="mt-0.5 break-all font-mono text-xs text-text">
                      {sslQuery.data.san.join(", ")}
                    </p>
                  </div>
                )}
                {sslQuery.data.validation_error && (
                  <div className="sm:col-span-2 lg:col-span-3">
                    <p className="text-xs text-status-down">{sslQuery.data.validation_error}</p>
                  </div>
                )}
              </div>
            )}
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader className="flex flex-row items-center justify-between space-y-0">
          <CardTitle>Per-region probe results (24h)</CardTitle>
          {regionFilter && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => {
                setCursor(null);
                setRegionFilter("");
              }}
            >
              Show all regions
            </Button>
          )}
        </CardHeader>
        <CardContent>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {(regionsQuery.data ?? []).map((item) => {
              const selected = regionFilter === item.region;
              return (
                <button
                  key={item.region}
                  type="button"
                  onClick={() => {
                    setCursor(null);
                    setRegionFilter(selected ? "" : item.region);
                  }}
                  className={`rounded-lg border p-3 text-left transition-colors ${
                    selected
                      ? "border-primary bg-primary/10"
                      : "border-border bg-background hover:border-border-strong"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-semibold text-text">
                      {item.region}
                    </span>
                    <Badge
                      variant={
                        item.latest_success === null || item.latest_success === undefined
                          ? "secondary"
                          : item.latest_success
                            ? "success"
                            : "destructive"
                      }
                    >
                      {item.latest_success === null || item.latest_success === undefined
                        ? "Pending"
                        : item.latest_success
                          ? "Up"
                          : "Down"}
                    </Badge>
                  </div>
                  <div className="mt-2 flex items-center justify-between text-xs text-muted">
                    <span>Uptime: {formatUptimePct(item.uptime_24h)}</span>
                    <span className="font-mono">{formatDurationMs(item.avg_response_ms_24h)}</span>
                  </div>
                </button>
              );
            })}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 space-y-0">
          <CardTitle>Check history</CardTitle>
          <div className="flex items-center gap-2">
            <select
              aria-label="Filter by region"
              value={regionFilter}
              onChange={(e) => {
                setCursor(null);
                setRegionFilter(e.target.value);
              }}
              className="h-8 rounded-md border border-border-strong bg-surface px-2.5 text-xs"
            >
              <option value="">All regions</option>
              {(monitor.regions ?? ["us-east"]).map((reg) => (
                <option key={reg} value={reg}>
                  {reg}
                </option>
              ))}
            </select>
            <select
              aria-label="Filter check results"
              value={successFilter === null ? "all" : successFilter ? "ok" : "fail"}
              onChange={(e) => {
                setCursor(null);
                const val = e.target.value;
                setSuccessFilter(val === "all" ? null : val === "ok");
              }}
              className="h-8 rounded-md border border-border-strong bg-surface px-2.5 text-xs"
            >
              <option value="all">All checks</option>
              <option value="ok">Passing only</option>
              <option value="fail">Failures only</option>
            </select>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          {checksQuery.error ? (
            <ErrorState error={checksQuery.error} onRetry={() => void checksQuery.refetch()} />
          ) : (
            <DataTable
              loading={checksQuery.isLoading}
              rows={checksQuery.data?.data ?? []}
              rowKey={(row) => `${row.id}-${row.checked_at}`}
              columns={[
                {
                  key: "result",
                  header: "Result",
                  render: (row) =>
                    row.in_maintenance ? (
                      <Badge variant="warning">Maintenance</Badge>
                    ) : (
                      <Badge variant={row.success ? "success" : "destructive"}>
                        {row.success ? "Pass" : row.error_kind || "Fail"}
                      </Badge>
                    ),
                },
                {
                  key: "region",
                  header: "Region",
                  render: (row) => (
                    <Badge variant="secondary" className="font-mono text-[11px]">
                      {row.region || "us-east"}
                    </Badge>
                  ),
                },
                {
                  key: "status",
                  header: "Status",
                  render: (row) => (
                    <span className="font-mono text-xs">{row.status_code ?? "—"}</span>
                  ),
                },
                {
                  key: "time",
                  header: "Response",
                  render: (row) => (
                    <span className="font-mono text-xs">{formatDurationMs(row.response_time_ms)}</span>
                  ),
                },
                {
                  key: "checked_at",
                  header: "Checked",
                  render: (row) => (
                    <span className="text-xs text-muted">
                      <RelativeTime value={row.checked_at} />
                    </span>
                  ),
                },
                {
                  key: "message",
                  header: "Details",
                  render: (row) => (
                    <span className="text-xs text-muted">{row.error_message || "OK"}</span>
                  ),
                },
              ]}
              empty={
                <EmptyState
                  title="No checks yet"
                  description="No checks yet. The first check runs within a minute of creating the monitor."
                />
              }
            />
          )}

          {checksQuery.data?.next_cursor && (
            <div className="flex justify-end">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setCursor(checksQuery.data?.next_cursor ?? null)}
              >
                Load older checks
              </Button>
            </div>
          )}
        </CardContent>
      </Card>

      <ConfirmDialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        title="Delete monitor"
        description="Scheduled checks will stop immediately and historical data will be hidden."
        confirmLabel="Delete monitor"
        destructive
        loading={deleting}
        onConfirm={handleDelete}
      />
    </div>
  );
}
