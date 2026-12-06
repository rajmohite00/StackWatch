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
  if (pct === null || pct === undefined) return "bg-border-strong";
  if (pct >= 99.5) return "bg-status-up";
  if (pct >= 95) return "bg-status-degraded";
  return "bg-status-down";
}

export function UptimeBar({ days }: UptimeBarProps) {
  if (days.length === 0) {
    return <p className="text-sm text-muted">No uptime history yet.</p>;
  }

  return (
    <div className="space-y-1.5">
      <div className="flex h-8 items-stretch gap-[2px]" role="img" aria-label="90-day uptime history">
        {days.map((day) => (
          <div
            key={day.date}
            title={`${day.date}: ${formatUptimePct(day.uptime_pct)}`}
            className={cn("flex-1 rounded-[2px] transition-opacity hover:opacity-80", barColor(day.uptime_pct))}
          />
        ))}
      </div>
      <div className="flex justify-between text-xs text-muted">
        <span>{days[0]?.date}</span>
        <span>Today</span>
      </div>
    </div>
  );
}
