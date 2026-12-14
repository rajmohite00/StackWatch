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

export function ResponseTimeChart({
  points,
  deployments = [],
  range,
  thresholdMs,
}: ResponseTimeChartProps) {
  if (points.length === 0) {
    return (
      <div className="flex h-[260px] items-center justify-center rounded-xl border border-dashed border-border text-sm text-muted">
        Not enough data for this range yet.
      </div>
    );
  }

  const chartData = points.map((pt) => ({
    label: new Date(pt.t).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
      ...(range !== "24h" ? { month: "short", day: "numeric" } : {}),
    }),
    p50_ms: pt.p50_ms,
    p95_ms: pt.p95_ms,
  }));

  return (
    <div className="space-y-2">
      <div className="h-[260px] w-full lg:h-[320px]">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={chartData} margin={{ top: 16, right: 16, left: 4, bottom: 0 }}>
            <defs>
              <linearGradient id="p95-fill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="var(--accent)" stopOpacity={0.15} />
                <stop offset="95%" stopColor="var(--accent)" stopOpacity={0} />
              </linearGradient>
              <linearGradient id="p50-fill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="var(--text-muted)" stopOpacity={0.08} />
                <stop offset="95%" stopColor="var(--text-muted)" stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" strokeOpacity={0.6} />
            <XAxis
              dataKey="label"
              tick={{ fontSize: 11, fill: "var(--text-muted)" }}
              minTickGap={28}
              axisLine={{ stroke: "var(--border)" }}
              tickLine={false}
            />
            <YAxis
              tick={{ fontSize: 11, fill: "var(--text-muted)" }}
              unit=" ms"
              width={60}
              axisLine={false}
              tickLine={false}
            />
            <Tooltip
              contentStyle={{
                backgroundColor: "var(--surface)",
                borderColor: "var(--border)",
                borderRadius: "10px",
                fontSize: "12px",
                boxShadow: "var(--shadow-elevated)",
              }}
              labelStyle={{ color: "var(--text)", fontWeight: 600 }}
            />
            {thresholdMs && (
              <ReferenceLine
                y={thresholdMs}
                stroke="var(--status-degraded)"
                strokeDasharray="4 4"
                label={{ value: `${thresholdMs} ms`, position: "right", fontSize: 11, fill: "var(--status-degraded)" }}
              />
            )}
            {deployments.map((dep) => (
              <ReferenceLine
                key={dep.id}
                x={new Date(dep.finished_at).toLocaleTimeString([], {
                  hour: "2-digit",
                  minute: "2-digit",
                })}
                stroke="var(--accent)"
                strokeDasharray="3 3"
                strokeOpacity={0.6}
              />
            ))}
            <Area
              type="monotone"
              dataKey="p50_ms"
              name="p50"
              stroke="var(--text-muted)"
              strokeDasharray="4 4"
              strokeWidth={1.5}
              dot={false}
              connectNulls
              fill="url(#p50-fill)"
            />
            <Area
              type="monotone"
              dataKey="p95_ms"
              name="p95"
              stroke="var(--accent)"
              strokeWidth={2}
              dot={false}
              connectNulls
              fill="url(#p95-fill)"
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
      {(range === "30d" || range === "90d") && (
        <p className="text-xs text-muted">Long-range percentiles are approximated from hourly rollups.</p>
      )}
    </div>
  );
}
