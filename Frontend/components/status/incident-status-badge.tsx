import { Badge } from "@/components/ui/badge";
import type { IncidentStatus } from "@/lib/api/queries/incidents";

const STATUS_CONFIG: Record<
  IncidentStatus,
  { label: string; variant: "destructive" | "warning" | "success" }
> = {
  open: { label: "Open", variant: "destructive" },
  acknowledged: { label: "Acknowledged", variant: "warning" },
  resolved: { label: "Resolved", variant: "success" },
};

export function IncidentStatusBadge({
  status,
  className,
}: {
  status: IncidentStatus;
  className?: string;
}) {
  const cfg = STATUS_CONFIG[status] ?? STATUS_CONFIG.open;
  return (
    <Badge variant={cfg.variant} className={className}>
      {cfg.label}
    </Badge>
  );
}
