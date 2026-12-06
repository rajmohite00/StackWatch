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
          <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
          <XAxis dataKey="metric" tick={{ fontSize: 12, fill: "var(--text-muted)" }} />
          <YAxis tick={{ fontSize: 12, fill: "var(--text-muted)" }} unit=" ms" width={64} />
          <Tooltip
            contentStyle={{
              backgroundColor: "var(--surface)",
              borderColor: "var(--border)",
              borderRadius: "8px",
              fontSize: "12px",
            }}
          />
          <Legend wrapperStyle={{ fontSize: "12px" }} />
          <Bar dataKey="before" name="Before" fill="var(--text-muted)" radius={[4, 4, 0, 0]} />
          <Bar dataKey="after" name="After" fill={afterColor} radius={[4, 4, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
