import { queryOptions } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";

export type MonitorRead = components["schemas"]["MonitorRead"];
export type MonitorCreateInput = components["schemas"]["MonitorCreate"];
export type MonitorUpdateInput = components["schemas"]["MonitorUpdate"];
export type MonitorAssertion = components["schemas"]["MonitorAssertion"];
export type MonitorHeaderInput = components["schemas"]["MonitorHeaderInput"];
export type CheckResultRead = components["schemas"]["CheckResultRead"];
export type MonitorMetricsRead = components["schemas"]["MonitorMetricsRead"];
export type SslCheckRead = components["schemas"]["SslCheckRead"];
export type MetricsRange = "24h" | "7d" | "30d" | "90d";

export const monitorKeys = {
  list: (projectId: string) => ["project", projectId, "monitors"] as const,
  detail: (monitorId: string) => ["monitor", monitorId] as const,
  ssl: (monitorId: string) => ["monitor", monitorId, "ssl"] as const,
  metrics: (monitorId: string, range: MetricsRange) =>
    ["monitor", monitorId, "metrics", range] as const,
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

export const monitorMetricsQueryOptions = (monitorId: string, range: MetricsRange) =>
  queryOptions({
    queryKey: monitorKeys.metrics(monitorId, range),
    queryFn: () =>
      apiFetch<{ data: MonitorMetricsRead }>(`/monitors/${monitorId}/metrics?range=${range}`).then(
        (r) => r.data
      ),
    refetchInterval: 30_000,
  });

export const monitorChecksQueryOptions = (
  monitorId: string,
  params: { success?: boolean | null; cursor?: string | null } = {}
) => {
  const qs = new URLSearchParams();
  if (params.success !== null && params.success !== undefined) {
    qs.set("success", String(params.success));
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
