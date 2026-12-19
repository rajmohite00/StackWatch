"use client";

import { useId } from "react";
import type { MonitorStatusValue } from "@/components/status/status-dot";

export type SparklineProps = {
  points: number[];
  /** Colours the live point at the end of the trace. */
  status?: MonitorStatusValue;
  width?: number;
  height?: number;
};

const STATUS_COLOR: Record<MonitorStatusValue, string> = {
  up: "var(--status-up)",
  degraded: "var(--status-degraded)",
  down: "var(--status-down)",
  paused: "var(--status-paused)",
  unknown: "var(--status-paused)",
};

/**
 * Latency trace in a neutral ink. The last check ends in a dot coloured by the
 * current status, so the trace reads like a live instrument.
 */
export function Sparkline({ points, status = "unknown", width = 112, height = 32 }: SparklineProps) {
  const gradId = useId().replace(/:/g, "");

  const values = points.filter((v) => Number.isFinite(v));
  if (values.length < 2) {
    return <span className="font-mono text-xs text-subtle">No data</span>;
  }

  const pad = 3;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = Math.max(1, max - min);
  const toY = (v: number) => height - pad - ((v - min) / span) * (height - pad * 2);
  const toX = (i: number) => pad + (i / (values.length - 1)) * (width - pad * 2);

  // Smooth the trace with simple cubic segments.
  let d = `M ${toX(0).toFixed(1)} ${toY(values[0]).toFixed(1)}`;
  for (let i = 1; i < values.length; i++) {
    const x0 = toX(i - 1);
    const y0 = toY(values[i - 1]);
    const x1 = toX(i);
    const y1 = toY(values[i]);
    const cx = (x0 + x1) / 2;
    d += ` C ${cx.toFixed(1)} ${y0.toFixed(1)}, ${cx.toFixed(1)} ${y1.toFixed(1)}, ${x1.toFixed(1)} ${y1.toFixed(1)}`;
  }
  const lastX = toX(values.length - 1);
  const lastY = toY(values[values.length - 1]);
  const area = `${d} L ${lastX.toFixed(1)} ${height} L ${toX(0).toFixed(1)} ${height} Z`;

  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      aria-hidden="true"
      className="shrink-0 overflow-visible"
    >
      <defs>
        <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="var(--text)" stopOpacity="0.08" />
          <stop offset="100%" stopColor="var(--text)" stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={area} fill={`url(#${gradId})`} />
      <path
        d={d}
        fill="none"
        stroke="var(--text-subtle)"
        strokeWidth="1.5"
        strokeLinejoin="round"
        strokeLinecap="round"
      />
      <circle cx={lastX} cy={lastY} r="4.5" fill={STATUS_COLOR[status]} opacity="0.18" />
      <circle cx={lastX} cy={lastY} r="2.25" fill={STATUS_COLOR[status]} />
    </svg>
  );
}
