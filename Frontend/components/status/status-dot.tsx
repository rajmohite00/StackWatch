import { cn } from "@/lib/utils";

export type MonitorStatusValue = "up" | "down" | "degraded" | "paused" | "unknown";

const DOT_STYLES: Record<MonitorStatusValue, string> = {
  up: "text-status-up",
  down: "text-status-down",
  degraded: "text-status-degraded",
  paused: "text-status-paused",
  unknown: "text-status-paused",
};

export type StatusDotProps = {
  status: MonitorStatusValue;
  className?: string;
};

/**
 * The StackWatch signature: a small live status dot. Only a monitor that is
 * down gets a slow ring, because that is the one state that needs attention.
 */
export function StatusDot({ status, className }: StatusDotProps) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "relative inline-block h-2 w-2 shrink-0 rounded-full bg-current",
        DOT_STYLES[status] ?? DOT_STYLES.unknown,
        status === "down" && "sw-beat",
        (status === "paused" || status === "unknown") && "opacity-70",
        className
      )}
    />
  );
}
