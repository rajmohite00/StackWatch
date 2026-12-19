"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, RefreshCw } from "lucide-react";
import { BrandMark } from "@/components/layout/brand";
import { UptimeBar } from "@/components/charts/uptime-bar";
import { RelativeTime } from "@/components/feedback/relative-time";
import { IncidentStatusBadge } from "@/components/status/incident-status-badge";
import { SeverityBadge } from "@/components/status/severity-badge";
import { StatusBadge } from "@/components/status/status-badge";
import { StatusDot, type MonitorStatusValue } from "@/components/status/status-dot";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/lib/api/errors";
import type { IncidentSeverity, IncidentStatus } from "@/lib/api/queries/incidents";
import { publicStatusQueryOptions } from "@/lib/api/queries/projects";
import { formatUptimePct } from "@/lib/format/numbers";

function toMonitorStatus(value: string): MonitorStatusValue {
  if (value === "up" || value === "degraded" || value === "down" || value === "paused") {
    return value;
  }
  return "unknown";
}

function toSeverity(value: string): IncidentSeverity {
  if (value === "critical" || value === "major") return value;
  return "minor";
}

function toIncidentStatus(value: string): IncidentStatus {
  if (value === "open" || value === "acknowledged") return value;
  return "resolved";
}

export default function PublicStatusPage() {
  const params = useParams<{ slug: string }>();
  const tz = useMemo(() => {
    try {
      return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
    } catch {
      return "UTC";
    }
  }, []);

  const statusQuery = useQuery(publicStatusQueryOptions(params.slug, tz));

  if (statusQuery.isLoading) {
    return (
      <main className="mx-auto max-w-3xl space-y-6 px-4 py-12" role="status" aria-label="Loading status">
        <div className="space-y-3 border-b border-border pb-6">
          <Skeleton className="h-7 w-56" />
          <Skeleton className="h-3.5 w-72" />
        </div>
        <Skeleton className="h-20 w-full rounded-xl" />
        <Skeleton className="h-24 w-full rounded-xl" />
        <Skeleton className="h-40 w-full rounded-xl" />
      </main>
    );
  }

  if (statusQuery.error) {
    const isNotFound = statusQuery.error instanceof ApiError && statusQuery.error.status === 404;
    return (
      <main className="mx-auto max-w-xl px-4 py-16 text-center">
        <Card>
          <CardHeader>
            <CardTitle>{isNotFound ? "Status page not found" : "Unable to load status"}</CardTitle>
            <CardDescription>
              {isNotFound
                ? "This status page does not exist or has been disabled by the project owner."
                : statusQuery.error.message}
            </CardDescription>
          </CardHeader>
          <CardContent className="flex justify-center gap-3">
            {!isNotFound && (
              <Button variant="outline" size="sm" onClick={() => void statusQuery.refetch()}>
                Retry
              </Button>
            )}
            <Button asChild size="sm">
              <Link href="/">Back to StackWatch</Link>
            </Button>
          </CardContent>
        </Card>
      </main>
    );
  }

  const data = statusQuery.data;
  if (!data) return null;

  const overall = toMonitorStatus(data.status);
  const headline =
    overall === "up"
      ? "All systems operational"
      : overall === "degraded"
        ? "Some systems are degraded"
        : overall === "down"
          ? "Service disruption"
          : overall === "paused"
            ? "Monitoring paused"
            : "Status not yet available";
  const bannerTone =
    overall === "up"
      ? "border-status-up/20 bg-status-up-soft"
      : overall === "degraded"
        ? "border-status-degraded/20 bg-status-degraded-soft"
        : overall === "down"
          ? "border-status-down/20 bg-status-down-soft"
          : "border-border bg-surface-raised";

  return (
    <main className="min-h-screen bg-background">
      <div className="sw-page-enter mx-auto max-w-3xl space-y-6 px-4 py-12 text-text">
        <header className="flex flex-wrap items-start justify-between gap-4 border-b border-border pb-6">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-2xl font-medium tracking-[-0.015em]">{data.title}</h1>
              <Badge variant="secondary" className="text-xs">
                {data.environment}
              </Badge>
            </div>
            {data.description && <p className="text-sm text-muted">{data.description}</p>}
          </div>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              aria-label="Refresh status"
              onClick={() => void statusQuery.refetch()}
            >
              <RefreshCw className={statusQuery.isFetching ? "h-4 w-4 animate-spin" : "h-4 w-4"} strokeWidth={1.75} />
            </Button>
          </div>
        </header>

        <section
          className={`flex items-center gap-3 rounded-xl border px-5 py-4 ${bannerTone}`}
          aria-live="polite"
        >
          <StatusDot status={overall} className="h-2.5 w-2.5" />
          <p className="text-[15px] font-medium text-text">{headline}</p>
        </section>

        <section className="grid grid-cols-3 divide-x divide-border rounded-xl border border-border bg-surface">
          {[
            { label: "Uptime, 24 h", value: data.uptime.h24 },
            { label: "Uptime, 7 d", value: data.uptime.d7 },
            { label: "Uptime, 30 d", value: data.uptime.d30 },
          ].map((item) => (
            <div key={item.label} className="px-5 py-4">
              <p className="text-[13px] text-muted">{item.label}</p>
              <p className="mt-2 text-2xl font-medium tracking-[-0.02em] text-text tabular-nums">
                {formatUptimePct(item.value)}
              </p>
            </div>
          ))}
        </section>

        <Card>
          <CardHeader>
            <CardTitle>Uptime, last 90 days</CardTitle>
          </CardHeader>
          <CardContent>
            <UptimeBar days={data.uptime_days} />
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Service components</CardTitle>
          </CardHeader>
          <CardContent>
            {data.monitors.length === 0 ? (
              <p className="text-sm text-muted">No monitors configured for this service yet</p>
            ) : (
              <div className="divide-y divide-border overflow-hidden rounded-lg border border-border">
                {data.monitors.map((monitor) => (
                  <div
                    key={monitor.id}
                    className="flex items-center justify-between gap-3 px-4 py-3 text-sm"
                  >
                    <div className="flex min-w-0 items-center gap-2.5">
                      <span className="truncate font-medium text-text">{monitor.name}</span>
                      <Badge variant="secondary" className="font-mono text-[11px]">
                        {monitor.type}
                      </Badge>
                    </div>
                    <StatusBadge status={toMonitorStatus(monitor.current_state)} />
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Incidents, last 14 days</CardTitle>
          </CardHeader>
          <CardContent>
            {data.recent_incidents.length === 0 ? (
              <div className="flex items-center gap-2.5 text-sm text-muted">
                <CheckCircle2 className="h-4 w-4 shrink-0 text-status-up" strokeWidth={1.75} />
                <span>No incidents reported in the past 14 days</span>
              </div>
            ) : (
              <div className="divide-y divide-border">
                {data.recent_incidents.map((inc) => (
                  <div
                    key={inc.id}
                    className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm first:pt-0 last:pb-0"
                  >
                    <div className="space-y-1">
                      <p className="font-medium text-text">{inc.title}</p>
                      <p className="text-xs text-subtle">
                        Opened <RelativeTime value={inc.opened_at} />
                        {inc.resolved_at && (
                          <>
                            {" "}
                            · Resolved <RelativeTime value={inc.resolved_at} />
                          </>
                        )}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <SeverityBadge severity={toSeverity(inc.severity)} />
                      <IncidentStatusBadge status={toIncidentStatus(inc.status)} />
                    </div>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        <footer className="flex items-center justify-between border-t border-border pt-4 text-xs text-subtle">
          <span>
            Updated <RelativeTime value={data.generated_at} />
          </span>
          <Link href="/" className="inline-flex items-center gap-1.5 transition-colors duration-150 hover:text-text">
            <BrandMark className="h-4 w-4" />
            Powered by StackWatch
          </Link>
        </footer>
      </div>
    </main>
  );
}
