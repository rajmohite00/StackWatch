"use client";

import { VerdictBadge } from "@/components/status/verdict-badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import type { DeploymentComparisonRead } from "@/lib/api/queries/deployments";
import { formatDurationMs } from "@/lib/format/duration";
import { formatUptimePct } from "@/lib/format/numbers";

function formatPctDelta(beforeVal: number | null | undefined, afterVal: number | null | undefined): string {
  if (
    beforeVal === null ||
    beforeVal === undefined ||
    afterVal === null ||
    afterVal === undefined ||
    beforeVal === 0
  ) {
    return "—";
  }
  const pct = ((afterVal - beforeVal) / beforeVal) * 100;
  const sign = pct > 0 ? "+" : "";
  return `${sign}${pct.toFixed(1)}%`;
}

function formatErrorRatePct(rate: number): string {
  return `${(rate * 100).toFixed(2)}%`;
}

export function ComparisonTable({ comparison }: { comparison: DeploymentComparisonRead }) {
  const { before, after, verdict } = comparison;
  const reasons = comparison.reasons ?? [];

  const p50Delta = formatPctDelta(before.p50_ms, after.p50_ms);
  const p95Delta = formatPctDelta(before.p95_ms, after.p95_ms);
  const errDiff = (after.error_rate - before.error_rate) * 100;
  const errDeltaStr = `${errDiff > 0 ? "+" : ""}${errDiff.toFixed(2)} pp`;

  const rows = [
    {
      metric: "Samples",
      beforeVal: String(before.samples),
      afterVal: String(after.samples),
      delta: "—",
      tone: "text-muted",
    },
    {
      metric: "Uptime",
      beforeVal: formatUptimePct(before.uptime_pct),
      afterVal: formatUptimePct(after.uptime_pct),
      delta:
        before.uptime_pct !== null &&
        before.uptime_pct !== undefined &&
        after.uptime_pct !== null &&
        after.uptime_pct !== undefined
          ? `${after.uptime_pct - before.uptime_pct > 0 ? "+" : ""}${(after.uptime_pct - before.uptime_pct).toFixed(2)}%`
          : "—",
      tone:
        (after.uptime_pct ?? 100) < (before.uptime_pct ?? 100) - 0.5
          ? "text-status-down"
          : (after.uptime_pct ?? 0) > (before.uptime_pct ?? 0) + 0.5
            ? "text-status-up"
            : "text-muted",
    },
    {
      metric: "Error rate",
      beforeVal: formatErrorRatePct(before.error_rate),
      afterVal: formatErrorRatePct(after.error_rate),
      delta: errDeltaStr,
      tone:
        errDiff >= 2
          ? "text-status-down"
          : errDiff <= -2
            ? "text-status-up"
            : "text-muted",
    },
    {
      metric: "p50 latency",
      beforeVal: formatDurationMs(before.p50_ms),
      afterVal: formatDurationMs(after.p50_ms),
      delta: p50Delta,
      tone:
        after.p50_ms && before.p50_ms && after.p50_ms >= before.p50_ms * 1.25
          ? "text-status-down"
          : after.p50_ms && before.p50_ms && after.p50_ms <= before.p50_ms * 0.8
            ? "text-status-up"
            : "text-muted",
    },
    {
      metric: "p95 latency",
      beforeVal: formatDurationMs(before.p95_ms),
      afterVal: formatDurationMs(after.p95_ms),
      delta: p95Delta,
      tone:
        after.p95_ms && before.p95_ms && after.p95_ms >= before.p95_ms * 1.3
          ? "text-status-down"
          : after.p95_ms && before.p95_ms && after.p95_ms <= before.p95_ms * 0.8
            ? "text-status-up"
            : "text-muted",
    },
  ];

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="text-sm font-semibold text-text">{comparison.monitor.name}</span>
          <span className="rounded border border-border bg-background px-1.5 py-0.5 text-[11px] uppercase text-muted">
            {comparison.phase}
          </span>
        </div>
        <VerdictBadge verdict={verdict} />
      </div>

      <div className="overflow-x-auto rounded-lg border border-border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Metric</TableHead>
              <TableHead>Before</TableHead>
              <TableHead>After</TableHead>
              <TableHead className="text-right">Change</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((r) => (
              <TableRow key={r.metric}>
                <TableCell className="font-medium text-text">{r.metric}</TableCell>
                <TableCell className="font-mono text-xs tabular-nums text-muted">
                  {r.beforeVal}
                </TableCell>
                <TableCell className="font-mono text-xs tabular-nums text-text">
                  {r.afterVal}
                </TableCell>
                <TableCell className={`text-right font-mono text-xs tabular-nums ${r.tone}`}>
                  {r.delta}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>

      {reasons.length > 0 && (
        <ul className="space-y-1 text-xs text-muted">
          {reasons.map((reason, idx) => (
            <li key={`${reason.rule}-${idx}`}>
              <span className="font-mono text-text">{reason.rule}</span>: {reason.message}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
