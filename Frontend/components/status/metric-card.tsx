import type { LucideIcon } from "lucide-react";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

export type MetricCardProps = {
  label: string;
  value: string | number;
  unit?: string;
  delta?: string;
  deltaTone?: "good" | "bad" | "neutral";
  loading?: boolean;
  /** Optional small status marker shown next to the label. */
  tone?: "good" | "warn" | "bad" | "neutral";
  /** @deprecated Stat cards are numbers; icons are no longer rendered. */
  icon?: LucideIcon;
  /** @deprecated Kept for compatibility; has no visual effect. */
  iconColor?: "blue" | "green" | "red" | "amber" | "purple" | "gray";
};

const DELTA_CLASSES: Record<NonNullable<MetricCardProps["deltaTone"]>, string> = {
  good: "text-status-up",
  bad: "text-status-down",
  neutral: "text-subtle",
};

const TONE_DOT: Record<NonNullable<MetricCardProps["tone"]>, string | null> = {
  good: "bg-status-up",
  warn: "bg-status-degraded",
  bad: "bg-status-down",
  neutral: null,
};

export function MetricCard({
  label,
  value,
  unit,
  delta,
  deltaTone = "neutral",
  loading = false,
  tone = "neutral",
}: MetricCardProps) {
  const dot = TONE_DOT[tone];
  return (
    <Card className="flex min-h-[112px] flex-col justify-between p-5">
      <p className="flex items-center gap-2 text-[13px] leading-4 text-muted">
        {dot && <span aria-hidden="true" className={cn("h-1.5 w-1.5 rounded-full", dot)} />}
        <span>{label}</span>
      </p>
      {loading ? (
        <Skeleton className="mt-4 h-7 w-24" />
      ) : (
        <div className="mt-4 flex items-baseline gap-1.5">
          <span className="text-[28px] font-medium leading-none tracking-[-0.02em] text-text tabular-nums">
            {value}
          </span>
          {unit && <span className="text-xs text-subtle">{unit}</span>}
        </div>
      )}
      {delta && !loading ? (
        <p className={cn("mt-2 text-xs", DELTA_CLASSES[deltaTone])}>{delta}</p>
      ) : null}
    </Card>
  );
}
