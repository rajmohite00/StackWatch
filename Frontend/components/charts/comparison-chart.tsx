"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { DeploymentComparisonRead } from "@/lib/api/queries/deployments";

export function ComparisonChart({ comparison }: { comparison: DeploymentComparisonRead }) {
  const { before, after, verdict } = comparison;

  const data = [
    {
      metric: "Avg",
      before: before.avg_ms ?? 0,
      after: after.avg_ms ?? 0,
    },
    {
      metric: "p50",
      before: before.p50_ms ?? 0,
      after: after.p50_ms ?? 0,
    },
    {
      metric: "p95",
      before: before.p95_ms ?? 0,
      after: after.p95_ms ?? 0,
    },
    {
      metric: "p99",
      before: before.p99_ms ?? 0,
      after: after.p99_ms ?? 0,
    },
  ];

  const afterColor = verdict === "regressed" ? "var(--status-down)" : "var(--accent)";

  return (
    <div className="h-[220px] w-full">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
          <CartesianGrid vertical={false} stroke="var(--border)" />
          <XAxis
            dataKey="metric"
            tick={{ fontSize: 11, fill: "var(--text-subtle)", fontFamily: "var(--font-mono)" }}
            axisLine={false}
            tickLine={false}
          />
          <YAxis
            tick={{ fontSize: 11, fill: "var(--text-subtle)", fontFamily: "var(--font-mono)" }}
            unit=" ms"
            width={64}
            axisLine={false}
            tickLine={false}
          />
          <Tooltip
            cursor={{ fill: "var(--surface-raised)" }}
            contentStyle={{
              backgroundColor: "var(--surface)",
              borderColor: "var(--border)",
              borderRadius: "10px",
              fontSize: "12px",
              boxShadow: "var(--shadow-elevated)",
            }}
            labelStyle={{ color: "var(--text)" }}
          />
          <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: "12px", color: "var(--text-muted)" }} />
          <Bar dataKey="before" name="Before" fill="var(--border-strong)" radius={[4, 4, 0, 0]} maxBarSize={28} />
          <Bar dataKey="after" name="After" fill={afterColor} radius={[4, 4, 0, 0]} maxBarSize={28} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
