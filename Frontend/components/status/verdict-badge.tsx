import { Badge } from "@/components/ui/badge";
import type { ComparisonVerdict } from "@/lib/api/queries/deployments";

export type VerdictValue = ComparisonVerdict | "pending";

const VERDICT_CONFIG: Record<
  VerdictValue,
  { label: string; variant: "success" | "destructive" | "warning" | "secondary" }
> = {
  improved: { label: "Improved", variant: "success" },
  unchanged: { label: "Unchanged", variant: "secondary" },
  regressed: { label: "Regressed", variant: "destructive" },
  insufficient_data: { label: "Insufficient data", variant: "secondary" },
  pending: { label: "Evaluating", variant: "warning" },
};

export function VerdictBadge({
  verdict,
  className,
}: {
  verdict: VerdictValue;
  className?: string;
}) {
  const cfg = VERDICT_CONFIG[verdict] ?? VERDICT_CONFIG.insufficient_data;
  return (
    <Badge variant={cfg.variant} className={className}>
      {cfg.label}
    </Badge>
  );
}
