import type { LucideIcon } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

export type MetricCardProps = {
  label: string;
  value: string | number;
  unit?: string;
  delta?: string;
  deltaTone?: "good" | "bad" | "neutral";
  loading?: boolean;
  icon?: LucideIcon;
  iconColor?: "blue" | "green" | "red" | "amber" | "purple" | "gray";
};

const DELTA_CLASSES: Record<NonNullable<MetricCardProps["deltaTone"]>, string> = {
  good: "text-status-up",
  bad: "text-status-down",
  neutral: "text-muted",
};

const ICON_STYLES: Record<NonNullable<MetricCardProps["iconColor"]>, string> = {
  blue: "bg-blue-50 text-blue-500 dark:bg-blue-950 dark:text-blue-400",
  green: "bg-emerald-50 text-emerald-500 dark:bg-emerald-950 dark:text-emerald-400",
  red: "bg-red-50 text-red-500 dark:bg-red-950 dark:text-red-400",
  amber: "bg-amber-50 text-amber-500 dark:bg-amber-950 dark:text-amber-400",
  purple: "bg-purple-50 text-purple-500 dark:bg-purple-950 dark:text-purple-400",
  gray: "bg-zinc-100 text-zinc-500 dark:bg-zinc-800 dark:text-zinc-400",
};

export function MetricCard({
  label,
  value,
  unit,
  delta,
  deltaTone = "neutral",
  loading = false,
  icon: Icon,
  iconColor = "blue",
}: MetricCardProps) {
  return (
    <Card>
      <CardContent className="p-5">
        <div className="flex items-start justify-between gap-3">
          <p className="text-sm font-medium text-muted leading-none">{label}</p>
          {Icon && (
            <div
              className={cn(
                "flex h-9 w-9 shrink-0 items-center justify-center rounded-full",
                ICON_STYLES[iconColor]
              )}
            >
              <Icon className="h-4.5 w-4.5" strokeWidth={2} />
            </div>
          )}
        </div>
        {loading ? (
          <Skeleton className="mt-3 h-8 w-24" />
        ) : (
          <div className="mt-2 flex items-baseline gap-1.5">
            <span className="font-mono text-2xl font-bold tabular-nums text-text tracking-tight">
              {value}
            </span>
            {unit && <span className="text-xs text-muted">{unit}</span>}
          </div>
        )}
        {delta && !loading && (
          <p className={cn("mt-1 text-xs font-medium", DELTA_CLASSES[deltaTone])}>{delta}</p>
        )}
      </CardContent>
    </Card>
  );
}
