"use client";

import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Globe, Layers, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useActiveOrg } from "@/hooks/use-active-org";
import { ApiError } from "@/lib/api/errors";
import {
  bulkCreateMonitors,
  discoverMonitorPages,
  monitorKeys,
} from "@/lib/api/queries/monitors";
import { projectKeys } from "@/lib/api/queries/projects";

interface BulkCandidateRow {
  url: string;
  name: string;
  path: string;
  source: string;
  alreadyMonitored: boolean;
  selected: boolean;
}

interface BulkMonitorDialogProps {
  projectId: string;
  defaultUrl?: string | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

const INTERVAL_OPTIONS = [
  { value: 60, label: "Every 1 minute" },
  { value: 300, label: "Every 5 minutes" },
  { value: 900, label: "Every 15 minutes" },
  { value: 1800, label: "Every 30 minutes" },
  { value: 3600, label: "Every 1 hour" },
];

function deriveLabelFromUrl(rawUrl: string): { name: string; path: string } {
  try {
    const parsed = new URL(rawUrl);
    const trimmed = parsed.pathname.replace(/^\/+|\/+$/g, "");
    const name = trimmed
      ? trimmed
          .split(/[-_/]+/)
          .filter(Boolean)
          .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
          .join(" ")
          .slice(0, 80)
      : "Home";
    return {
      name: name || "Page",
      path: `${parsed.pathname || "/"}${parsed.search}`,
    };
  } catch {
    return { name: rawUrl.slice(0, 80), path: rawUrl };
  }
}

export function BulkMonitorDialog({
  projectId,
  defaultUrl,
  open,
  onOpenChange,
}: BulkMonitorDialogProps) {
  const queryClient = useQueryClient();
  const { org } = useActiveOrg();

  const [mode, setMode] = useState<"scan" | "paste">("scan");
  const [scanUrl, setScanUrl] = useState(defaultUrl ?? "");
  const [pasteText, setPasteText] = useState("");
  const [scanning, setScanning] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [summary, setSummary] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [rows, setRows] = useState<BulkCandidateRow[]>([]);

  const [intervalSeconds, setIntervalSeconds] = useState(300);
  const [expectedStatusCodes, setExpectedStatusCodes] = useState("200-399");
  const [failureThreshold, setFailureThreshold] = useState(3);

  useEffect(() => {
    if (open && defaultUrl && !scanUrl) {
      setScanUrl(defaultUrl);
    }
  }, [defaultUrl, open, scanUrl]);

  async function handleScan(e: React.FormEvent) {
    e.preventDefault();
    setErrorMsg(null);
    setSummary(null);
    setScanning(true);
    try {
      const res = await discoverMonitorPages(projectId, {
        url: scanUrl.trim(),
        max_pages: 25,
      });
      setSummary(res.source_summary);
      setRows(
        res.candidates.map((c) => ({
          url: c.url,
          name: c.name,
          path: c.path,
          source: c.source,
          alreadyMonitored: c.already_monitored,
          selected: !c.already_monitored,
        }))
      );
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Failed to scan target website.");
    } finally {
      setScanning(false);
    }
  }

  function handleParseUrls() {
    setErrorMsg(null);
    const lines = pasteText
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean);
    if (lines.length === 0) {
      setErrorMsg("Enter at least one http:// or https:// URL per line.");
      return;
    }
    const seen = new Set<string>();
    const parsed: BulkCandidateRow[] = [];
    for (const line of lines.slice(0, 50)) {
      if (seen.has(line)) continue;
      seen.add(line);
      const { name, path } = deriveLabelFromUrl(line);
      parsed.push({
        url: line,
        name,
        path,
        source: "manual",
        alreadyMonitored: false,
        selected: true,
      });
    }
    setSummary(`Loaded ${parsed.length} URL(s) from paste list.`);
    setRows(parsed);
  }

  const selectedRows = rows.filter((r) => r.selected && !r.alreadyMonitored);

  function toggleAll(checked: boolean) {
    setRows((prev) =>
      prev.map((row) => (row.alreadyMonitored ? row : { ...row, selected: checked }))
    );
  }

  async function handleCreateBulk() {
    if (selectedRows.length === 0) {
      setErrorMsg("Select at least one new page URL to monitor.");
      return;
    }
    setErrorMsg(null);
    setSubmitting(true);
    try {
      const res = await bulkCreateMonitors(projectId, {
        items: selectedRows.map((r) => ({
          name: r.name.trim() || "Page",
          url: r.url,
        })),
        type: "http",
        method: "GET",
        interval_seconds: intervalSeconds,
        expected_status_codes: expectedStatusCodes.trim() || "200-399",
        timeout_ms: 15000,
        failure_threshold: failureThreshold,
        recovery_threshold: 2,
        follow_redirects: true,
        ssl_check_enabled: true,
        skip_duplicates: true,
      });
      await queryClient.invalidateQueries({ queryKey: monitorKeys.list(projectId) });
      if (org) {
        await queryClient.invalidateQueries({ queryKey: projectKeys.list(org.id) });
        await queryClient.invalidateQueries({ queryKey: projectKeys.overview(org.id) });
      }
      const createdCount = res.created.length;
      const skippedCount = res.skipped_urls.length;
      toast.success(
        skippedCount > 0
          ? `Created ${createdCount} monitor(s); skipped ${skippedCount} duplicate(s).`
          : `Created ${createdCount} monitor(s).`
      );
      setRows([]);
      setSummary(null);
      onOpenChange(false);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Failed to create monitors.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Scan website &amp; add multiple monitors</DialogTitle>
          <DialogDescription>
            Automatically discover subpages from a website or paste a list of URLs to create
            monitors in one step.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4">
          <div className="flex gap-2">
            <Button
              type="button"
              size="sm"
              variant={mode === "scan" ? "default" : "outline"}
              onClick={() => setMode("scan")}
            >
              <Globe className="h-3.5 w-3.5" />
              <span>Scan website</span>
            </Button>
            <Button
              type="button"
              size="sm"
              variant={mode === "paste" ? "default" : "outline"}
              onClick={() => setMode("paste")}
            >
              <Layers className="h-3.5 w-3.5" />
              <span>Paste URLs</span>
            </Button>
          </div>

          {errorMsg && (
            <p
              role="alert"
              className="sw-fade-in rounded-lg border border-status-down/20 bg-status-down-soft px-3 py-2.5 text-sm text-status-down"
            >
              {errorMsg}
            </p>
          )}

          {mode === "scan" ? (
            <form onSubmit={(e) => void handleScan(e)} className="flex flex-col gap-2 sm:flex-row">
              <div className="flex-1 space-y-1">
                <Label htmlFor="bulk-scan-url" className="sr-only">
                  Website URL to scan
                </Label>
                <Input
                  id="bulk-scan-url"
                  type="url"
                  required
                  placeholder="https://example.com"
                  value={scanUrl}
                  onChange={(e) => setScanUrl(e.target.value)}
                />
              </div>
              <Button type="submit" disabled={scanning}>
                {scanning ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    <span>Scanning…</span>
                  </>
                ) : (
                  <span>Scan pages</span>
                )}
              </Button>
            </form>
          ) : (
            <div className="space-y-2">
              <Label htmlFor="bulk-paste-urls">URLs (one per line, up to 50)</Label>
              <Textarea
                id="bulk-paste-urls"
                rows={4}
                placeholder={"https://example.com/\nhttps://example.com/pricing\nhttps://example.com/api/health"}
                value={pasteText}
                onChange={(e) => setPasteText(e.target.value)}
              />
              <Button type="button" variant="outline" size="sm" onClick={handleParseUrls}>
                Load URLs
              </Button>
            </div>
          )}

          {summary && <p className="text-xs text-muted">{summary}</p>}

          {rows.length > 0 && (
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-text">
                  {selectedRows.length} selected to create
                </span>
                <div className="flex gap-2">
                  <Button type="button" variant="ghost" size="sm" onClick={() => toggleAll(true)}>
                    Select all
                  </Button>
                  <Button type="button" variant="ghost" size="sm" onClick={() => toggleAll(false)}>
                    Clear
                  </Button>
                </div>
              </div>

              <div className="max-h-56 space-y-2 overflow-y-auto rounded-lg border border-border p-2.5">
                {rows.map((row, idx) => (
                  <div
                    key={row.url}
                    className="flex flex-col gap-2 rounded-md border border-border bg-background p-2 sm:flex-row sm:items-center"
                  >
                    <label className="flex shrink-0 items-center gap-2 text-xs">
                      <input
                        type="checkbox"
                        checked={row.selected}
                        disabled={row.alreadyMonitored}
                        aria-label={`Select ${row.url}`}
                        onChange={(e) => {
                          const checked = e.target.checked;
                          setRows((prev) =>
                            prev.map((item, i) => (i === idx ? { ...item, selected: checked } : item))
                          );
                        }}
                      />
                      <span className="sr-only">{row.url}</span>
                    </label>
                    <Input
                      aria-label={`Monitor name for ${row.path}`}
                      value={row.name}
                      disabled={row.alreadyMonitored}
                      maxLength={80}
                      className="h-8 sm:w-44"
                      onChange={(e) => {
                        const val = e.target.value;
                        setRows((prev) =>
                          prev.map((item, i) => (i === idx ? { ...item, name: val } : item))
                        );
                      }}
                    />
                    <span className="min-w-0 flex-1 truncate font-mono text-xs text-muted">
                      {row.url}
                    </span>
                    {row.alreadyMonitored ? (
                      <Badge variant="secondary" className="shrink-0 text-[10px]">
                        Already monitored
                      </Badge>
                    ) : (
                      <Badge variant="secondary" className="shrink-0 text-[10px]">
                        {row.source}
                      </Badge>
                    )}
                  </div>
                ))}
              </div>

              <div className="grid gap-3 sm:grid-cols-3">
                <div className="space-y-1">
                  <Label htmlFor="bulk-interval">Interval</Label>
                  <select
                    id="bulk-interval"
                    value={intervalSeconds}
                    onChange={(e) => setIntervalSeconds(Number(e.target.value))}
                    className="h-9 w-full rounded-lg border border-border-strong bg-surface px-3 text-sm"
                  >
                    {INTERVAL_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="space-y-1">
                  <Label htmlFor="bulk-status">Expected status</Label>
                  <Input
                    id="bulk-status"
                    value={expectedStatusCodes}
                    onChange={(e) => setExpectedStatusCodes(e.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="bulk-fail-th">Failure threshold</Label>
                  <Input
                    id="bulk-fail-th"
                    type="number"
                    min={1}
                    max={5}
                    value={failureThreshold}
                    onChange={(e) => setFailureThreshold(Number(e.target.value))}
                  />
                </div>
              </div>
            </div>
          )}
        </div>

        <DialogFooter className="pt-2">
          <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button
            type="button"
            disabled={submitting || selectedRows.length === 0}
            onClick={() => void handleCreateBulk()}
          >
            {submitting
              ? "Creating…"
              : `Create ${selectedRows.length} monitor${selectedRows.length === 1 ? "" : "s"}`}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
