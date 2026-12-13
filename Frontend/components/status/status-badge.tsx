import { StatusDot, type MonitorStatusValue } from "@/components/status/status-dot";
import { cn } from "@/lib/utils";

const STATUS_META: Record<MonitorStatusValue, { label: string; classes: string }> = {
  up: {
    label: "Operational",
    classes: "border-status-up/20 bg-status-up-soft text-status-up",
  },
  degraded: {
    label: "Degraded",
    classes: "border-status-degraded/20 bg-status-degraded-soft text-status-degraded",
  },
  down: {
    label: "Down",
    classes: "border-status-down/20 bg-status-down-soft text-status-down",
  },
  paused: {
    label: "Paused",
    classes: "border-border bg-surface-raised text-muted",
  },
  unknown: {
    label: "No data",
    classes: "border-border bg-surface-raised text-muted",
  },
};

export type StatusBadgeProps = {
  status: MonitorStatusValue;
  className?: string;
};

export function StatusBadge({ status, className }: StatusBadgeProps) {
  const meta = STATUS_META[status] ?? STATUS_META.unknown;
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-semibold shadow-sm sm:px-3 sm:py-1",
        meta.classes,
        className
      )}
    >
      <StatusDot status={status} />
      <span>{meta.label}</span>
    </span>
  );
}
