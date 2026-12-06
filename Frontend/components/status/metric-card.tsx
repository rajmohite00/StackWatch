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
};

const DELTA_CLASSES: Record<NonNullable<MetricCardProps["deltaTone"]>, string> = {
  good: "text-status-up",
  bad: "text-status-down",
  neutral: "text-muted",
};

export function MetricCard({
  label,
  value,
  unit,
  delta,
  deltaTone = "neutral",
  loading = false,
}: MetricCardProps) {
  return (
    <Card>
      <CardContent className="p-5">
        <p className="text-xs font-medium text-muted">{label}</p>
        {loading ? (
          <Skeleton className="mt-2 h-8 w-24" />
        ) : (
          <div className="mt-1.5 flex items-baseline gap-1.5">
            <span className="font-mono text-2xl font-semibold tabular-nums text-text">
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
