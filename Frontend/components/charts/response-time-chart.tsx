"use client";

import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  type TooltipProps,
} from "recharts";
import type { components } from "@/lib/api/schema";

type MetricPoint = components["schemas"]["MetricPointRead"];
type DeploymentMarker = components["schemas"]["DeploymentMarkerRead"];

export type ResponseTimeChartProps = {
  points: MetricPoint[];
  deployments?: DeploymentMarker[];
  range: string;
  thresholdMs?: number | null;
};

const TICK = {
  fontSize: 11,
  fill: "var(--text-subtle)",
  fontFamily: "var(--font-mono)",
};

function formatMs(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  if (value >= 1000) return `${(value / 1000).toFixed(value >= 10_000 ? 0 : 1)} s`;
  return `${Math.round(value)} ms`;
}

function ChartTooltip({ active, payload, label }: TooltipProps<number, string>) {
  if (!active || !payload || payload.length === 0) return null;
  const p95 = payload.find((p) => p.dataKey === "p95_ms")?.value;
  const p50 = payload.find((p) => p.dataKey === "p50_ms")?.value;
  return (
    <div className="min-w-[148px] rounded-lg border border-border bg-surface px-3 py-2 text-xs shadow-[var(--shadow-elevated)]">
      <p className="mb-1.5 font-mono text-subtle">{label}</p>
      <div className="flex items-center justify-between gap-4">
        <span className="flex items-center gap-1.5 text-muted">
          <span className="h-0.5 w-3 rounded-full bg-accent" />
          p95
        </span>
        <span className="font-mono text-text tabular-nums">{formatMs(p95 as number)}</span>
      </div>
      <div className="mt-1 flex items-center justify-between gap-4">
        <span className="flex items-center gap-1.5 text-muted">
          <span className="h-0.5 w-3 rounded-full bg-subtle" />
          p50
        </span>
        <span className="font-mono text-text tabular-nums">{formatMs(p50 as number)}</span>
      </div>
    </div>
  );
}

export function ResponseTimeChart({
  points,
  deployments = [],
  range,
  thresholdMs,
}: ResponseTimeChartProps) {
  if (points.length === 0) {
    return (
      <div className="flex h-[260px] flex-col items-center justify-center gap-1 rounded-xl border border-dashed border-border-strong text-center lg:h-[320px]">
        <p className="text-sm text-text">Not enough data for this range yet</p>
        <p className="text-xs text-subtle">Checks appear here a few minutes after they run</p>
      </div>
    );
  }

  const formatLabel = (iso: string) =>
    new Date(iso).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
      ...(range !== "24h" ? { month: "short", day: "numeric" } : {}),
    });

  const chartData = points.map((pt) => ({
    label: formatLabel(pt.t),
    p50_ms: pt.p50_ms,
    p95_ms: pt.p95_ms,
  }));

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-4 text-xs text-muted">
        <span className="flex items-center gap-1.5">
          <span className="h-0.5 w-4 rounded-full bg-accent" />
          p95
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-0 w-4 border-t border-dashed border-subtle" />
          p50
        </span>
        {deployments.length > 0 && (
          <span className="flex items-center gap-1.5">
            <span className="h-3 w-0 border-l border-dashed border-text/50" />
            Deploy
          </span>
        )}
        {thresholdMs ? (
          <span className="flex items-center gap-1.5">
            <span className="h-0 w-4 border-t border-dashed border-status-degraded" />
            Threshold
          </span>
        ) : null}
      </div>
      <div className="h-[260px] w-full lg:h-[320px]">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={chartData} margin={{ top: 8, right: 20, left: 0, bottom: 0 }}>
            <defs>
              <linearGradient id="sw-p95-fill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="var(--accent)" stopOpacity={0.14} />
                <stop offset="100%" stopColor="var(--accent)" stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid vertical={false} stroke="var(--border)" />
            <XAxis
              dataKey="label"
              tick={TICK}
              minTickGap={32}
              axisLine={false}
              tickLine={false}
              tickMargin={8}
            />
            <YAxis
              tick={TICK}
              tickFormatter={(v: number) => formatMs(v)}
              width={64}
              axisLine={false}
              tickLine={false}
              tickMargin={4}
            />
            <Tooltip
              content={<ChartTooltip />}
              cursor={{ stroke: "var(--border-strong)", strokeWidth: 1 }}
              animationDuration={120}
            />
            {thresholdMs ? (
              <ReferenceLine
                y={thresholdMs}
                stroke="var(--status-degraded)"
                strokeDasharray="4 4"
                strokeOpacity={0.8}
              />
            ) : null}
            {deployments.map((dep) => (
              <ReferenceLine
                key={dep.id}
                x={formatLabel(dep.finished_at)}
                stroke="var(--text)"
                strokeOpacity={0.35}
                strokeDasharray="2 3"
              />
            ))}
            <Area
              type="monotone"
              dataKey="p50_ms"
              name="p50"
              stroke="var(--text-subtle)"
              strokeDasharray="4 4"
              strokeWidth={1.25}
              dot={false}
              activeDot={false}
              connectNulls
              fill="none"
              animationDuration={600}
              animationEasing="ease-out"
            />
            <Area
              type="monotone"
              dataKey="p95_ms"
              name="p95"
              stroke="var(--accent)"
              strokeWidth={1.75}
              dot={false}
              activeDot={{ r: 3.5, strokeWidth: 2, stroke: "var(--surface)", fill: "var(--accent)" }}
              connectNulls
              fill="url(#sw-p95-fill)"
              animationDuration={600}
              animationEasing="ease-out"
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
      {(range === "30d" || range === "90d") && (
        <p className="text-xs text-subtle">Long-range percentiles are approximated from hourly rollups</p>
      )}
    </div>
  );
}
