import { queryOptions } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";

export type MonitorRead = components["schemas"]["MonitorRead"];
export type MonitorCreateInput = components["schemas"]["MonitorCreate"];
export type MonitorUpdateInput = components["schemas"]["MonitorUpdate"];
export type MonitorAssertion = components["schemas"]["MonitorAssertion"];
export type MonitorHeaderInput = components["schemas"]["MonitorHeaderInput"];
export type MonitorDiscoverRead = components["schemas"]["MonitorDiscoverRead"];
export type DiscoveredMonitorCandidate = components["schemas"]["DiscoveredMonitorCandidate"];
export type MonitorBulkCreateInput = components["schemas"]["MonitorBulkCreateRequest"];
export type MonitorBulkCreateRead = components["schemas"]["MonitorBulkCreateRead"];
export type CheckResultRead = components["schemas"]["CheckResultRead"];
export type MonitorMetricsRead = components["schemas"]["MonitorMetricsRead"];
export type MonitorRegionSummaryRead = components["schemas"]["MonitorRegionSummaryRead"];
export type SslCheckRead = components["schemas"]["SslCheckRead"];
export type MetricsRange = "24h" | "7d" | "30d" | "90d";

export const monitorKeys = {
  list: (projectId: string) => ["project", projectId, "monitors"] as const,
  detail: (monitorId: string) => ["monitor", monitorId] as const,
  ssl: (monitorId: string) => ["monitor", monitorId, "ssl"] as const,
  regions: (monitorId: string) => ["monitor", monitorId, "regions"] as const,
  metrics: (monitorId: string, range: MetricsRange, region = "") =>
    ["monitor", monitorId, "metrics", range, region] as const,
  checks: (monitorId: string, filterKey: string) =>
    ["monitor", monitorId, "checks", filterKey] as const,
};

export const monitorsListQueryOptions = (projectId: string) =>
  queryOptions({
    queryKey: monitorKeys.list(projectId),
    queryFn: () =>
      apiFetch<{ data: MonitorRead[] }>(`/projects/${projectId}/monitors`).then((r) => r.data),
    refetchInterval: 30_000,
  });

export const monitorDetailQueryOptions = (monitorId: string) =>
  queryOptions({
    queryKey: monitorKeys.detail(monitorId),
    queryFn: () => apiFetch<{ data: MonitorRead }>(`/monitors/${monitorId}`).then((r) => r.data),
    refetchInterval: 30_000,
  });

export const monitorSslQueryOptions = (monitorId: string) =>
  queryOptions({
    queryKey: monitorKeys.ssl(monitorId),
    queryFn: () =>
      apiFetch<{ data: SslCheckRead | null }>(`/monitors/${monitorId}/ssl`).then((r) => r.data),
    refetchInterval: 60_000,
  });

export const monitorMetricsQueryOptions = (
  monitorId: string,
  range: MetricsRange,
  region?: string | null
) => {
  const cleanRegion = region?.trim() || "";
  const qs = new URLSearchParams({ range });
  if (cleanRegion) qs.set("region", cleanRegion);
  return queryOptions({
    queryKey: monitorKeys.metrics(monitorId, range, cleanRegion),
    queryFn: () =>
      apiFetch<{ data: MonitorMetricsRead }>(`/monitors/${monitorId}/metrics?${qs.toString()}`).then(
        (r) => r.data
      ),
    refetchInterval: 30_000,
  });
};

export const monitorRegionsQueryOptions = (monitorId: string) =>
  queryOptions({
    queryKey: monitorKeys.regions(monitorId),
    queryFn: () =>
      apiFetch<{ data: MonitorRegionSummaryRead[] }>(`/monitors/${monitorId}/regions`).then(
        (r) => r.data
      ),
    refetchInterval: 30_000,
  });

export const monitorChecksQueryOptions = (
  monitorId: string,
  params: { success?: boolean | null; region?: string | null; cursor?: string | null } = {}
) => {
  const qs = new URLSearchParams();
  if (params.success !== null && params.success !== undefined) {
    qs.set("success", String(params.success));
  }
  if (params.region) {
    qs.set("region", params.region);
  }
  if (params.cursor) {
    qs.set("cursor", params.cursor);
  }
  const queryStr = qs.toString();
  return queryOptions({
    queryKey: monitorKeys.checks(monitorId, queryStr),
    queryFn: () =>
      apiFetch<{ data: CheckResultRead[]; next_cursor: string | null }>(
        `/monitors/${monitorId}/checks${queryStr ? `?${queryStr}` : ""}`
      ),
    refetchInterval: 30_000,
  });
};

export async function createMonitor(
  projectId: string,
  input: MonitorCreateInput
): Promise<MonitorRead> {
  const res = await apiFetch<{ data: MonitorRead }>(`/projects/${projectId}/monitors`, {
    method: "POST",
    body: input,
  });
  return res.data;
}

export async function updateMonitor(
  monitorId: string,
  input: MonitorUpdateInput
): Promise<MonitorRead> {
  const res = await apiFetch<{ data: MonitorRead }>(`/monitors/${monitorId}`, {
    method: "PATCH",
    body: input,
  });
  return res.data;
}

export async function deleteMonitor(monitorId: string): Promise<void> {
  await apiFetch<void>(`/monitors/${monitorId}`, { method: "DELETE" });
}

export async function pauseMonitor(monitorId: string): Promise<MonitorRead> {
  const res = await apiFetch<{ data: MonitorRead }>(`/monitors/${monitorId}/pause`, {
    method: "POST",
  });
  return res.data;
}

export async function resumeMonitor(monitorId: string): Promise<MonitorRead> {
  const res = await apiFetch<{ data: MonitorRead }>(`/monitors/${monitorId}/resume`, {
    method: "POST",
  });
  return res.data;
}

export async function testMonitorConfig(
  projectId: string,
  input: MonitorCreateInput
): Promise<CheckResultRead> {
  const res = await apiFetch<{ data: CheckResultRead }>(`/projects/${projectId}/monitors/test`, {
    method: "POST",
    body: input,
  });
  return res.data;
}

export async function discoverMonitorPages(
  projectId: string,
  input: { url: string; max_pages?: number }
): Promise<MonitorDiscoverRead> {
  const res = await apiFetch<{ data: MonitorDiscoverRead }>(
    `/projects/${projectId}/monitors/discover`,
    {
      method: "POST",
      body: input,
    }
  );
  return res.data;
}

export async function bulkCreateMonitors(
  projectId: string,
  input: MonitorBulkCreateInput
): Promise<MonitorBulkCreateRead> {
  const res = await apiFetch<{ data: MonitorBulkCreateRead }>(
    `/projects/${projectId}/monitors/bulk`,
    {
      method: "POST",
      body: input,
    }
  );
  return res.data;
}
