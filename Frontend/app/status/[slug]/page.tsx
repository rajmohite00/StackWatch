"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { Activity, CheckCircle2, RefreshCw } from "lucide-react";
import { UptimeBar } from "@/components/charts/uptime-bar";
import { RelativeTime } from "@/components/feedback/relative-time";
import { IncidentStatusBadge } from "@/components/status/incident-status-badge";
import { SeverityBadge } from "@/components/status/severity-badge";
import { StatusBadge } from "@/components/status/status-badge";
import type { MonitorStatusValue } from "@/components/status/status-dot";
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
      <main className="mx-auto max-w-3xl space-y-6 px-4 py-10">
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-36 w-full" />
        <Skeleton className="h-48 w-full" />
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

  return (
    <main className="min-h-screen bg-background">
      <div className="mx-auto max-w-3xl space-y-6 px-4 py-10 text-text">
        <header className="flex flex-wrap items-start justify-between gap-4 border-b border-border pb-6">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-2xl font-bold tracking-tight">{data.title}</h1>
              <Badge variant="secondary" className="text-xs">
                {data.environment}
              </Badge>
            </div>
            {data.description && <p className="text-sm text-muted">{data.description}</p>}
          </div>
          <div className="flex items-center gap-2">
            <StatusBadge status={toMonitorStatus(data.status)} />
            <Button
              type="button"
              variant="ghost"
              size="sm"
              aria-label="Refresh status"
              onClick={() => void statusQuery.refetch()}
            >
              <RefreshCw className="h-4 w-4" />
            </Button>
          </div>
        </header>

        <section className="grid gap-3 sm:grid-cols-3">
          <Card>
            <CardContent className="pt-4">
              <p className="text-xs font-medium text-muted">24h uptime</p>
              <p className="mt-1.5 font-mono text-2xl font-bold tabular-nums text-text">
                {formatUptimePct(data.uptime.h24)}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="pt-4">
              <p className="text-xs font-medium text-muted">7d uptime</p>
              <p className="mt-1.5 font-mono text-2xl font-bold tabular-nums text-text">
                {formatUptimePct(data.uptime.d7)}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="pt-4">
              <p className="text-xs font-medium text-muted">30d uptime</p>
              <p className="mt-1.5 font-mono text-2xl font-bold tabular-nums text-text">
                {formatUptimePct(data.uptime.d30)}
              </p>
            </CardContent>
          </Card>
        </section>

        <Card>
          <CardHeader>
            <CardTitle>90-day uptime history</CardTitle>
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
              <p className="text-sm text-muted">No monitors configured for this service yet.</p>
            ) : (
              <div className="divide-y divide-border overflow-hidden rounded-lg border border-border">
                {data.monitors.map((monitor) => (
                  <div
                    key={monitor.id}
                    className="flex items-center justify-between gap-3 px-4 py-3 text-sm transition-colors hover:bg-surface-raised"
                  >
                    <div className="flex items-center gap-2">
                      <Activity className="h-4 w-4 shrink-0 text-muted" />
                      <span className="font-medium text-text">{monitor.name}</span>
                      <Badge variant="secondary" className="text-[11px] uppercase">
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
            <CardTitle>Recent incidents (14 days)</CardTitle>
          </CardHeader>
          <CardContent>
            {data.recent_incidents.length === 0 ? (
              <div className="flex items-center gap-2.5 rounded-lg bg-status-up-soft px-3 py-2.5 text-sm text-status-up">
                <CheckCircle2 className="h-4 w-4 shrink-0" />
                <span className="font-medium">No incidents reported in the past 14 days.</span>
              </div>
            ) : (
              <div className="space-y-2">
                {data.recent_incidents.map((inc) => (
                  <div
                    key={inc.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-surface-raised p-3 text-sm"
                  >
                    <div className="space-y-1">
                      <p className="font-medium text-text">{inc.title}</p>
                      <p className="text-xs text-muted">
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

        <footer className="flex items-center justify-between border-t border-border pt-4 text-xs text-muted">
          <span>
            Updated <RelativeTime value={data.generated_at} />
          </span>
          <Link href="/" className="font-medium text-accent hover:underline">
            Powered by StackWatch
          </Link>
        </footer>
      </div>
    </main>
  );
}
