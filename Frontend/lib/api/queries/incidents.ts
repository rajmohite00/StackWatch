import { queryOptions } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";

export type IncidentRead = components["schemas"]["IncidentRead"];
export type IncidentEventRead = components["schemas"]["IncidentEventRead"];
export type IncidentUpdateInput = components["schemas"]["IncidentUpdate"];
export type IncidentStatus = components["schemas"]["IncidentStatus"];
export type IncidentSeverity = components["schemas"]["IncidentSeverity"];
export type IncidentType = components["schemas"]["IncidentType"];

export type IncidentFilterParams = {
  status?: IncidentStatus | "";
  severity?: IncidentSeverity | "";
  type?: IncidentType | "";
  projectId?: string;
  monitorId?: string;
  cursor?: string | null;
  limit?: number;
};

function buildIncidentQueryString(params: IncidentFilterParams): string {
  const qs = new URLSearchParams();
  if (params.status) qs.set("status", params.status);
  if (params.severity) qs.set("severity", params.severity);
  if (params.type) qs.set("type", params.type);
  if (params.projectId) qs.set("project_id", params.projectId);
  if (params.monitorId) qs.set("monitor_id", params.monitorId);
  if (params.cursor) qs.set("cursor", params.cursor);
  if (params.limit) qs.set("limit", String(params.limit));
  return qs.toString();
}

export const incidentKeys = {
  orgList: (orgId: string, filterKey: string) =>
    ["org", orgId, "incidents", filterKey] as const,
  projectList: (projectId: string, filterKey: string) =>
    ["project", projectId, "incidents", filterKey] as const,
  detail: (incidentId: string) => ["incident", incidentId] as const,
  events: (incidentId: string) => ["incident", incidentId, "events"] as const,
};

export const orgIncidentsQueryOptions = (orgId: string, params: IncidentFilterParams = {}) => {
  const queryStr = buildIncidentQueryString(params);
  return queryOptions({
    queryKey: incidentKeys.orgList(orgId, queryStr),
    queryFn: () =>
      apiFetch<{ data: IncidentRead[]; next_cursor: string | null }>(
        `/organizations/${orgId}/incidents${queryStr ? `?${queryStr}` : ""}`
      ),
    refetchInterval: 30_000,
  });
};

export const projectIncidentsQueryOptions = (
  projectId: string,
  params: IncidentFilterParams = {}
) => {
  const queryStr = buildIncidentQueryString(params);
  return queryOptions({
    queryKey: incidentKeys.projectList(projectId, queryStr),
    queryFn: () =>
      apiFetch<{ data: IncidentRead[]; next_cursor: string | null }>(
        `/projects/${projectId}/incidents${queryStr ? `?${queryStr}` : ""}`
      ),
    refetchInterval: 30_000,
  });
};

export const incidentDetailQueryOptions = (incidentId: string) =>
  queryOptions({
    queryKey: incidentKeys.detail(incidentId),
    queryFn: () =>
      apiFetch<{ data: IncidentRead }>(`/incidents/${incidentId}`).then((r) => r.data),
    refetchInterval: 15_000,
  });

export const incidentEventsQueryOptions = (incidentId: string) =>
  queryOptions({
    queryKey: incidentKeys.events(incidentId),
    queryFn: () =>
      apiFetch<{ data: IncidentEventRead[] }>(`/incidents/${incidentId}/events`).then(
        (r) => r.data
      ),
    refetchInterval: 15_000,
  });

export async function updateIncidentStatus(
  incidentId: string,
  input: IncidentUpdateInput
): Promise<IncidentRead> {
  const res = await apiFetch<{ data: IncidentRead }>(`/incidents/${incidentId}`, {
    method: "PATCH",
    body: input,
  });
  return res.data;
}

export async function addIncidentNote(
  incidentId: string,
  note: string
): Promise<IncidentEventRead> {
  const res = await apiFetch<{ data: IncidentEventRead }>(`/incidents/${incidentId}/notes`, {
    method: "POST",
    body: { note },
  });
  return res.data;
}
