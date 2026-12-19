"use client";

import { formatUptimePct } from "@/lib/format/numbers";
import { cn } from "@/lib/utils";

export type UptimeDay = {
  date: string;
  uptime_pct?: number | null;
  incident_count?: number;
};

export type UptimeBarProps = {
  days: UptimeDay[];
};

function barColor(pct: number | null | undefined): string {
  if (pct === null || pct === undefined) return "bg-border-strong/70";
  if (pct >= 99.5) return "bg-status-up";
  if (pct >= 95) return "bg-status-degraded";
  return "bg-status-down";
}

export function UptimeBar({ days }: UptimeBarProps) {
  if (days.length === 0) {
    return <p className="text-sm text-muted">No uptime history yet</p>;
  }

  const known = days.filter((d) => typeof d.uptime_pct === "number");
  const average =
    known.length > 0
      ? known.reduce((sum, d) => sum + (d.uptime_pct as number), 0) / known.length
      : null;

  return (
    <div className="space-y-2">
      <div
        className="group/bar flex h-8 items-stretch gap-[2px]"
        role="img"
        aria-label={`${days.length}-day uptime history, average ${formatUptimePct(average)}`}
      >
        {days.map((day) => (
          <div
            key={day.date}
            title={`${day.date} · ${formatUptimePct(day.uptime_pct)}${
              day.incident_count ? ` · ${day.incident_count} incident${day.incident_count > 1 ? "s" : ""}` : ""
            }`}
            className={cn(
              "flex-1 rounded-[2px] transition-opacity duration-150 group-hover/bar:opacity-50 hover:!opacity-100",
              barColor(day.uptime_pct)
            )}
          />
        ))}
      </div>
      <div className="flex items-center justify-between font-mono text-[11px] text-subtle">
        <span>{days[0]?.date}</span>
        <span className="font-sans text-xs text-muted">
          {average !== null ? `${formatUptimePct(average)} average` : ""}
        </span>
        <span>Today</span>
      </div>
    </div>
  );
}
