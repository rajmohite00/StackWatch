import { cn } from "@/lib/utils";

export type MonitorStatusValue = "up" | "down" | "degraded" | "paused" | "unknown";

const DOT_STYLES: Record<MonitorStatusValue, string> = {
  up: "bg-status-up",
  down: "bg-status-down motion-safe:animate-pulse",
  degraded: "bg-status-degraded",
  paused: "bg-status-paused",
  unknown: "bg-status-paused",
};

export type StatusDotProps = {
  status: MonitorStatusValue;
  className?: string;
};

export function StatusDot({ status, className }: StatusDotProps) {
  return (
    <span
      aria-hidden="true"
      className={cn("inline-block h-2 w-2 shrink-0 rounded-full", DOT_STYLES[status], className)}
    />
  );
}
