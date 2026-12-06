import { Badge } from "@/components/ui/badge";
import type { IncidentSeverity } from "@/lib/api/queries/incidents";

const SEVERITY_CONFIG: Record<
  IncidentSeverity,
  { label: string; variant: "destructive" | "warning" | "secondary" }
> = {
  critical: { label: "Critical", variant: "destructive" },
  major: { label: "Major", variant: "warning" },
  minor: { label: "Minor", variant: "secondary" },
};

export function SeverityBadge({
  severity,
  className,
}: {
  severity: IncidentSeverity;
  className?: string;
}) {
  const cfg = SEVERITY_CONFIG[severity] ?? SEVERITY_CONFIG.minor;
  return (
    <Badge variant={cfg.variant} className={className}>
      {cfg.label}
    </Badge>
  );
}
