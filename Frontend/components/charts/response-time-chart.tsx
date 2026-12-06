"use client";

import {
  CartesianGrid,
  Line,
  LineChart,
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
      <div className="flex h-[260px] items-center justify-center rounded-lg border border-dashed border-border text-sm text-muted">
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
          <LineChart data={chartData} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
            <XAxis dataKey="label" tick={{ fontSize: 12, fill: "var(--text-muted)" }} minTickGap={24} />
            <YAxis tick={{ fontSize: 12, fill: "var(--text-muted)" }} unit=" ms" width={64} />
            <Tooltip
              contentStyle={{
                backgroundColor: "var(--surface)",
                borderColor: "var(--border)",
                borderRadius: "8px",
                fontSize: "12px",
              }}
            />
            {thresholdMs && (
              <ReferenceLine
                y={thresholdMs}
                stroke="var(--status-degraded)"
                strokeDasharray="4 4"
                label={{ value: `${thresholdMs} ms`, position: "right", fontSize: 11 }}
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
              />
            ))}
            <Line
              type="monotone"
              dataKey="p50_ms"
              name="p50"
              stroke="var(--text-muted)"
              strokeDasharray="4 4"
              dot={false}
              strokeWidth={1.75}
              connectNulls
            />
            <Line
              type="monotone"
              dataKey="p95_ms"
              name="p95"
              stroke="var(--accent)"
              dot={false}
              strokeWidth={2}
              connectNulls
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
      {(range === "30d" || range === "90d") && (
        <p className="text-xs text-muted">Long-range percentiles are approximated from hourly rollups.</p>
      )}
    </div>
  );
}
