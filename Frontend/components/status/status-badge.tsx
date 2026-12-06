import { StatusDot, type MonitorStatusValue } from "@/components/status/status-dot";
import { cn } from "@/lib/utils";

const STATUS_META: Record<MonitorStatusValue, { label: string; classes: string }> = {
  up: {
    label: "Operational",
    classes: "border-status-up/30 bg-status-up/10 text-status-up",
  },
  degraded: {
    label: "Degraded",
    classes: "border-status-degraded/30 bg-status-degraded/10 text-status-degraded",
  },
  down: {
    label: "Down",
    classes: "border-status-down/30 bg-status-down/10 text-status-down",
  },
  paused: {
    label: "Paused",
    classes: "border-border bg-background text-muted",
  },
  unknown: {
    label: "No data",
    classes: "border-border bg-background text-muted",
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
        "inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs font-medium",
        meta.classes,
        className
      )}
    >
      <StatusDot status={status} />
      <span>{meta.label}</span>
    </span>
  );
}
