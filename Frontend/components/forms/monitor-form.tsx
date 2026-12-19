"use client";

import { useState } from "react";
import { Play } from "lucide-react";
import { toast } from "sonner";
import { AssertionEditor } from "@/components/forms/assertion-editor";
import { HeaderEditor } from "@/components/forms/header-editor";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { Card, CardContent } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { ApiError } from "@/lib/api/errors";
import {
  testMonitorConfig,
  type CheckResultRead,
  type MonitorAssertion,
  type MonitorCreateInput,
  type MonitorHeaderInput,
  type MonitorRead,
} from "@/lib/api/queries/monitors";
import { formatDurationMs } from "@/lib/format/duration";

const REGION_OPTIONS = [
  { id: "us-east", label: "US East (Virginia)" },
  { id: "us-west", label: "US West (Oregon)" },
  { id: "eu-west", label: "EU West (Ireland)" },
  { id: "ap-south", label: "AP South (Mumbai)" },
  { id: "ap-northeast", label: "AP Northeast (Tokyo)" },
] as const;

export type MonitorFormProps = {
  projectId: string;
  initial?: MonitorRead;
  submitLabel: string;
  onSubmit: (payload: MonitorCreateInput) => Promise<void>;
  onCancel: () => void;
};

const INTERVAL_OPTIONS = [
  { value: 60, label: "1 minute" },
  { value: 300, label: "5 minutes" },
  { value: 900, label: "15 minutes" },
  { value: 1800, label: "30 minutes" },
  { value: 3600, label: "60 minutes" },
];

export function MonitorForm({
  projectId,
  initial,
  submitLabel,
  onSubmit,
  onCancel,
}: MonitorFormProps) {
  const [name, setName] = useState(initial?.name ?? "");
  const [type, setType] = useState<"http" | "api">(initial?.type ?? "http");
  const [url, setUrl] = useState(initial?.url ?? "");
  const [method, setMethod] = useState<"GET" | "HEAD" | "POST" | "PUT" | "PATCH" | "OPTIONS">(
    initial?.method ?? "GET"
  );
  const [headers, setHeaders] = useState<MonitorHeaderInput[]>(
    initial?.headers.map((h) => ({ name: h.name, value: null })) ?? []
  );
  const [body, setBody] = useState("");
  const [expectedStatus, setExpectedStatus] = useState(
    initial?.expected_status_codes ?? "200-399"
  );
  const [assertions, setAssertions] = useState<MonitorAssertion[]>(initial?.assertions ?? []);
  const [intervalSeconds, setIntervalSeconds] = useState(initial?.interval_seconds ?? 60);
  const [timeoutMs, setTimeoutMs] = useState(initial?.timeout_ms ?? 10000);
  const [failureThreshold, setFailureThreshold] = useState(initial?.failure_threshold ?? 2);
  const [recoveryThreshold, setRecoveryThreshold] = useState(initial?.recovery_threshold ?? 2);
  const [latencyThresholdMs, setLatencyThresholdMs] = useState(
    initial?.latency_threshold_ms ? String(initial.latency_threshold_ms) : ""
  );
  const [followRedirects, setFollowRedirects] = useState(initial?.follow_redirects ?? true);
  const [sslCheckEnabled, setSslCheckEnabled] = useState(initial?.ssl_check_enabled ?? true);
  const [regions, setRegions] = useState<string[]>(
    initial?.regions && initial.regions.length > 0 ? initial.regions : ["us-east"]
  );

  function toggleRegion(regionId: string) {
    setRegions((prev) => {
      if (prev.includes(regionId)) {
        return prev.length > 1 ? prev.filter((item) => item !== regionId) : prev;
      }
      return [...prev, regionId];
    });
  }

  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<CheckResultRead | null>(null);

  function buildPayload(): MonitorCreateInput {
    return {
      name,
      type,
      url,
      method: type === "http" && method !== "HEAD" ? "GET" : method,
      headers: headers.filter((h) => h.name.trim().length > 0),
      body: type === "api" && body.trim() ? body : null,
      expected_status_codes: expectedStatus,
      assertions: type === "api" ? assertions : [],
      interval_seconds: intervalSeconds,
      timeout_ms: timeoutMs,
      failure_threshold: failureThreshold,
      recovery_threshold: recoveryThreshold,
      latency_threshold_ms: latencyThresholdMs ? Number(latencyThresholdMs) : null,
      follow_redirects: followRedirects,
      ssl_check_enabled: sslCheckEnabled,
      regions,
    };
  }

  async function handleTest() {
    setErrorMsg(null);
    setTesting(true);
    try {
      const result = await testMonitorConfig(projectId, buildPayload());
      setTestResult(result);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Test check failed.");
    } finally {
      setTesting(false);
    }
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setErrorMsg(null);
    setSubmitting(true);
    try {
      await onSubmit(buildPayload());
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Unable to save monitor.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={(e) => void handleSubmit(e)} className="space-y-6">
      {errorMsg && (
        <p
          role="alert"
          className="rounded-md border border-status-down/30 bg-status-down/10 p-3 text-sm text-status-down"
        >
          {errorMsg}
        </p>
      )}

      <Card>
        <CardContent className="space-y-4 p-6">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="mon-name">Monitor name</Label>
              <Input
                id="mon-name"
                required
                maxLength={80}
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Checkout API health"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="mon-type">Monitor type</Label>
              <select
                id="mon-type"
                value={type}
                onChange={(e) => {
                  const next = e.target.value as "http" | "api";
                  setType(next);
                  if (next === "http") {
                    setMethod("GET");
                    setExpectedStatus("200-399");
                  } else {
                    setExpectedStatus("200-299");
                  }
                }}
                className="h-9 w-full rounded-lg border border-border-strong bg-surface px-3 text-sm"
              >
                <option value="http">Website (HTTP)</option>
                <option value="api">API endpoint</option>
              </select>
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-[120px_1fr]">
            <div className="space-y-1.5">
              <Label htmlFor="mon-method">Method</Label>
              <select
                id="mon-method"
                value={method}
                onChange={(e) =>
                  setMethod(
                    e.target.value as "GET" | "HEAD" | "POST" | "PUT" | "PATCH" | "OPTIONS"
                  )
                }
                className="h-9 w-full rounded-lg border border-border-strong bg-surface px-3 text-sm"
              >
                <option value="GET">GET</option>
                <option value="HEAD">HEAD</option>
                {type === "api" && (
                  <>
                    <option value="POST">POST</option>
                    <option value="PUT">PUT</option>
                    <option value="PATCH">PATCH</option>
                    <option value="OPTIONS">OPTIONS</option>
                  </>
                )}
              </select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="mon-url">URL</Label>
              <Input
                id="mon-url"
                type="url"
                required
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                placeholder="https://api.example.com/health"
              />
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-3">
            <div className="space-y-1.5">
              <Label htmlFor="mon-interval">Interval</Label>
              <select
                id="mon-interval"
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
            <div className="space-y-1.5">
              <Label htmlFor="mon-status">Expected status codes</Label>
              <Input
                id="mon-status"
                required
                value={expectedStatus}
                onChange={(e) => setExpectedStatus(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="mon-timeout">Timeout (ms)</Label>
              <Input
                id="mon-timeout"
                type="number"
                min={1000}
                max={30000}
                value={timeoutMs}
                onChange={(e) => setTimeoutMs(Number(e.target.value))}
              />
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-3">
            <div className="space-y-1.5">
              <Label htmlFor="mon-fail-th">Failure threshold</Label>
              <Input
                id="mon-fail-th"
                type="number"
                min={1}
                max={5}
                value={failureThreshold}
                onChange={(e) => setFailureThreshold(Number(e.target.value))}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="mon-rec-th">Recovery threshold</Label>
              <Input
                id="mon-rec-th"
                type="number"
                min={1}
                max={5}
                value={recoveryThreshold}
                onChange={(e) => setRecoveryThreshold(Number(e.target.value))}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="mon-lat">Latency threshold (ms)</Label>
              <Input
                id="mon-lat"
                type="number"
                min={1}
                placeholder="Optional"
                value={latencyThresholdMs}
                onChange={(e) => setLatencyThresholdMs(e.target.value)}
              />
            </div>
          </div>

          <div className="flex flex-wrap gap-6 pt-1">
            <label className="flex items-center gap-2 text-sm">
              <Switch checked={followRedirects} onCheckedChange={setFollowRedirects} />
              <span>Follow redirects (max 5)</span>
            </label>
            <label className="flex items-center gap-2 text-sm">
              <Switch checked={sslCheckEnabled} onCheckedChange={setSslCheckEnabled} />
              <span>SSL certificate check</span>
            </label>
          </div>

          <div className="space-y-2 border-t border-border pt-4">
            <Label>Probe worker regions (select 1–5)</Label>
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {REGION_OPTIONS.map((reg) => {
                const checked = regions.includes(reg.id);
                return (
                  <label
                    key={reg.id}
                    className="flex cursor-pointer items-center gap-2 rounded-lg border border-border bg-background px-3 py-2 text-xs"
                  >
                    <Checkbox
                      checked={checked}
                      onCheckedChange={() => toggleRegion(reg.id)}
                    />
                    <span className="font-mono text-text">{reg.id}</span>
                    <span className="truncate text-muted">{reg.label}</span>
                  </label>
                );
              })}
            </div>
          </div>

          {type === "api" && (
            <div className="space-y-4 border-t border-border pt-4">
              <div className="space-y-2">
                <Label>Custom request headers (encrypted at rest)</Label>
                <HeaderEditor headers={headers} onChange={setHeaders} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="mon-body">Request body (max 10 KB)</Label>
                <Textarea
                  id="mon-body"
                  value={body}
                  onChange={(e) => setBody(e.target.value)}
                  placeholder='{"ping":true}'
                />
              </div>
              <div className="space-y-2">
                <Label>Assertions (max 10)</Label>
                <AssertionEditor assertions={assertions} onChange={setAssertions} />
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      {testResult && (
        <Card>
          <CardContent className="space-y-2 p-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Badge variant={testResult.success ? "success" : "destructive"}>
                  {testResult.success ? "Test passed" : "Test failed"}
                </Badge>
                {testResult.status_code && (
                  <span className="font-mono text-xs text-muted">
                    HTTP {testResult.status_code}
                  </span>
                )}
                <span className="font-mono text-xs text-muted">
                  {formatDurationMs(testResult.response_time_ms)}
                </span>
              </div>
              {testResult.error_kind && (
                <span className="font-mono text-xs text-status-down">{testResult.error_kind}</span>
              )}
            </div>
            {testResult.error_message && (
              <p className="text-sm text-status-down">{testResult.error_message}</p>
            )}
          </CardContent>
        </Card>
      )}

      <div className="flex items-center justify-between gap-3">
        <Button type="button" variant="outline" disabled={testing} onClick={() => void handleTest()}>
          <Play className="h-3.5 w-3.5" />
          <span>{testing ? "Testing…" : "Test configuration"}</span>
        </Button>
        <div className="flex gap-2">
          <Button type="button" variant="outline" onClick={onCancel}>
            Cancel
          </Button>
          <Button type="submit" disabled={submitting}>
            {submitting && <Spinner />}
            {submitting ? "Saving…" : submitLabel}
          </Button>
        </div>
      </div>
    </form>
  );
}
