"use client";

import Link from "next/link";
import { Check, CheckCircle2, Download, Printer } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { RelativeTime } from "@/components/feedback/relative-time";
import { IncidentStatusBadge } from "@/components/status/incident-status-badge";
import { SeverityBadge } from "@/components/status/severity-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { downloadIncidentReportFile } from "@/lib/api/queries/ai";
import type { IncidentRead, IncidentStatus } from "@/lib/api/queries/incidents";

const TYPE_LABELS: Record<string, string> = {
  monitor_down: "Monitor down",
  performance_regression: "Performance regression",
  ssl_expiring: "SSL expiring",
  ssl_invalid: "SSL invalid",
  deployment_failed: "Deployment failed",
};

export type IncidentHeaderProps = {
  incident: IncidentRead;
  orgSlug: string;
  canManage: boolean;
  updating?: boolean;
  onTransition: (status: IncidentStatus, note?: string) => Promise<void>;
};

export function IncidentHeader({
  incident,
  orgSlug,
  canManage,
  updating = false,
  onTransition,
}: IncidentHeaderProps) {
  const [resolveOpen, setResolveOpen] = useState(false);
  const [resolveNote, setResolveNote] = useState("");
  const [downloadingFormat, setDownloadingFormat] = useState<"md" | "json" | null>(null);

  const hasReport = incident.latest_analysis?.status === "completed";

  async function handleDownloadReport(format: "md" | "json") {
    setDownloadingFormat(format);
    try {
      await downloadIncidentReportFile(incident.id, format);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to download report.");
    } finally {
      setDownloadingFormat(null);
    }
  }

  async function handleConfirmResolve(e: React.FormEvent) {
    e.preventDefault();
    await onTransition("resolved", resolveNote.trim() || undefined);
    setResolveNote("");
    setResolveOpen(false);
  }

  return (
    <div className="min-w-0 space-y-4 rounded-xl border border-border bg-surface p-4 sm:p-5">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div className="min-w-0 space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <SeverityBadge severity={incident.severity} />
            <IncidentStatusBadge status={incident.status} />
            <Badge variant="secondary">
              {TYPE_LABELS[incident.type] ?? incident.type}
            </Badge>
          </div>
          <h1 className="break-words text-lg font-medium leading-snug tracking-[-0.01em] text-text sm:text-xl">
            {incident.title}
          </h1>
          {incident.summary && (
            <p className="max-w-3xl break-words text-sm text-muted">{incident.summary}</p>
          )}
        </div>

        <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto sm:justify-end">
          {hasReport && (
            <>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={downloadingFormat !== null}
                onClick={() => void handleDownloadReport("md")}
              >
                <Download className="h-4 w-4" />
                <span>{downloadingFormat === "md" ? "Downloading…" : "Report MD"}</span>
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={downloadingFormat !== null}
                onClick={() => void handleDownloadReport("json")}
              >
                <Download className="h-4 w-4" />
                <span>{downloadingFormat === "json" ? "Downloading…" : "Report JSON"}</span>
              </Button>
              <Button asChild variant="outline" size="sm">
                <Link href={`/print/incidents/${incident.id}`} target="_blank" rel="noreferrer">
                  <Printer className="h-4 w-4" />
                  <span>Printable report</span>
                </Link>
              </Button>
            </>
          )}

          {canManage && incident.status !== "resolved" && (
            <>
              {incident.status === "open" && (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={updating}
                  onClick={() => void onTransition("acknowledged")}
                >
                  <Check className="h-4 w-4" />
                  <span>Acknowledge</span>
                </Button>
              )}
              <Button
                type="button"
                size="sm"
                disabled={updating}
                onClick={() => setResolveOpen(true)}
              >
                <CheckCircle2 className="h-4 w-4" />
                <span>Resolve incident</span>
              </Button>
            </>
          )}
        </div>
      </div>

      <div className="flex flex-wrap gap-x-6 gap-y-2 border-t border-border pt-3 text-xs text-muted">
        <div>
          <span className="font-medium text-text">Project: </span>
          <Link
            href={`/o/${orgSlug}/projects/${incident.project_id}`}
            className="text-accent hover:underline"
          >
            {incident.project_name ?? incident.project_id}
          </Link>
        </div>
        {incident.monitor_id && (
          <div>
            <span className="font-medium text-text">Monitor: </span>
            <Link
              href={`/o/${orgSlug}/projects/${incident.project_id}/monitors/${incident.monitor_id}`}
              className="text-accent hover:underline"
            >
              {incident.monitor_name ?? incident.monitor_id}
            </Link>
          </div>
        )}
        <div>
          <span className="font-medium text-text">Opened: </span>
          <RelativeTime value={incident.opened_at} />
        </div>
        {incident.acknowledged_at && (
          <div>
            <span className="font-medium text-text">Acknowledged: </span>
            <RelativeTime value={incident.acknowledged_at} />
            {incident.acknowledged_by_name ? ` by ${incident.acknowledged_by_name}` : ""}
          </div>
        )}
        {incident.resolved_at && (
          <div>
            <span className="font-medium text-text">Resolved: </span>
            <RelativeTime value={incident.resolved_at} />
            {incident.resolved_by_name
              ? ` by ${incident.resolved_by_name}`
              : incident.resolution === "auto"
                ? " (auto)"
                : ""}
          </div>
        )}
      </div>

      <Dialog open={resolveOpen} onOpenChange={setResolveOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Resolve incident</DialogTitle>
            <DialogDescription>
              Mark this incident as resolved and notify subscribed alert channels.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={(e) => void handleConfirmResolve(e)} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="resolve-note">Resolution note (optional)</Label>
              <Textarea
                id="resolve-note"
                value={resolveNote}
                onChange={(e) => setResolveNote(e.target.value)}
                placeholder="Describe root cause or mitigation steps…"
                rows={3}
                maxLength={2000}
              />
            </div>
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                onClick={() => setResolveOpen(false)}
                disabled={updating}
              >
                Cancel
              </Button>
              <Button type="submit" disabled={updating}>
                {updating && <Spinner />}
                {updating ? "Resolving…" : "Resolve incident"}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
