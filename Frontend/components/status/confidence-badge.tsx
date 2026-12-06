import { Badge } from "@/components/ui/badge";
import type { Confidence } from "@/lib/api/queries/ai";

const CONFIDENCE_CONFIG: Record<
  Confidence,
  { label: string; variant: "success" | "warning" | "secondary" }
> = {
  high: { label: "High confidence", variant: "success" },
  medium: { label: "Medium confidence", variant: "warning" },
  low: { label: "Low confidence", variant: "secondary" },
};

export function ConfidenceBadge({
  confidence,
  className,
}: {
  confidence: Confidence;
  className?: string;
}) {
  const cfg = CONFIDENCE_CONFIG[confidence] ?? CONFIDENCE_CONFIG.low;
  return (
    <Badge variant={cfg.variant} className={className}>
      {cfg.label}
    </Badge>
  );
}
