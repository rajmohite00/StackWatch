import { queryOptions } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";

export type ProjectRead = components["schemas"]["ProjectRead"];
export type ProjectCreateInput = components["schemas"]["ProjectCreate"];
export type ProjectUpdateInput = components["schemas"]["ProjectUpdate"];
export type ProjectSummaryRead = components["schemas"]["ProjectSummaryRead"];
export type OrganizationOverviewRead = components["schemas"]["OrganizationOverviewRead"];
export type DeployTokenRead = components["schemas"]["DeployTokenRead"];
export type DeployTokenCreatedRead = components["schemas"]["DeployTokenCreatedRead"];
export type PublicProjectStatusRead = components["schemas"]["PublicProjectStatusRead"];
export type ErrorEventRead = components["schemas"]["ErrorEventRead"];
export type MaintenanceWindowRead = components["schemas"]["MaintenanceWindowRead"];
export type MaintenanceWindowCreateInput = components["schemas"]["MaintenanceWindowCreate"];
export type RegressionThresholdsRead = components["schemas"]["RegressionThresholdsRead"];
export type RegressionThresholdsUpdate = components["schemas"]["RegressionThresholdsUpdate"];

export const projectKeys = {
  overview: (orgId: string) => ["org", orgId, "overview"] as const,
  list: (orgId: string) => ["org", orgId, "projects"] as const,
  detail: (projectId: string) => ["project", projectId] as const,
  summary: (projectId: string, tz: string) => ["project", projectId, "summary", tz] as const,
  deployTokens: (projectId: string) => ["project", projectId, "deploy-tokens"] as const,
  errorEvents: (projectId: string) => ["project", projectId, "error-events"] as const,
  maintenanceWindows: (projectId: string) =>
    ["project", projectId, "maintenance-windows"] as const,
  publicStatus: (slug: string, tz: string) => ["public", "status", slug, tz] as const,
};

export const orgOverviewQueryOptions = (orgId: string) =>
  queryOptions({
    queryKey: projectKeys.overview(orgId),
    queryFn: () =>
      apiFetch<{ data: OrganizationOverviewRead }>(`/organizations/${orgId}/overview`).then(
        (r) => r.data
      ),
    refetchInterval: 30_000,
  });

export const projectsListQueryOptions = (orgId: string) =>
  queryOptions({
    queryKey: projectKeys.list(orgId),
    queryFn: () =>
      apiFetch<{ data: ProjectRead[]; next_cursor: string | null }>(
        `/organizations/${orgId}/projects?limit=100`
      ).then((r) => r.data),
  });

export const projectDetailQueryOptions = (projectId: string) =>
  queryOptions({
    queryKey: projectKeys.detail(projectId),
    queryFn: () => apiFetch<{ data: ProjectRead }>(`/projects/${projectId}`).then((r) => r.data),
  });

export const projectSummaryQueryOptions = (projectId: string, tz = "UTC") =>
  queryOptions({
    queryKey: projectKeys.summary(projectId, tz),
    queryFn: () =>
      apiFetch<{ data: ProjectSummaryRead }>(
        `/projects/${projectId}/summary?tz=${encodeURIComponent(tz)}`
      ).then((r) => r.data),
    refetchInterval: 30_000,
  });

export const publicStatusQueryOptions = (slug: string, tz = "UTC") =>
  queryOptions({
    queryKey: projectKeys.publicStatus(slug, tz),
    queryFn: () =>
      apiFetch<{ data: PublicProjectStatusRead }>(
        `/public/status/${encodeURIComponent(slug)}?tz=${encodeURIComponent(tz)}`
      ).then((r) => r.data),
    refetchInterval: 30_000,
    retry: false,
  });

export const deployTokensQueryOptions = (projectId: string) =>
  queryOptions({
    queryKey: projectKeys.deployTokens(projectId),
    queryFn: () =>
      apiFetch<{ data: DeployTokenRead[] }>(`/projects/${projectId}/deploy-tokens`).then(
        (r) => r.data
      ),
  });

export const projectErrorEventsQueryOptions = (projectId: string, limit = 10) =>
  queryOptions({
    queryKey: projectKeys.errorEvents(projectId),
    queryFn: () =>
      apiFetch<{ data: ErrorEventRead[]; next_cursor: string | null }>(
        `/projects/${projectId}/error-events?limit=${limit}`
      ).then((r) => r.data),
  });

export async function createProject(orgId: string, input: ProjectCreateInput): Promise<ProjectRead> {
  const res = await apiFetch<{ data: ProjectRead }>(`/organizations/${orgId}/projects`, {
    method: "POST",
    body: input,
  });
  return res.data;
}

export async function updateProject(
  projectId: string,
  input: ProjectUpdateInput
): Promise<ProjectRead> {
  const res = await apiFetch<{ data: ProjectRead }>(`/projects/${projectId}`, {
    method: "PATCH",
    body: input,
  });
  return res.data;
}

export async function deleteProject(projectId: string): Promise<void> {
  await apiFetch<void>(`/projects/${projectId}`, { method: "DELETE" });
}

export async function createDeployToken(
  projectId: string,
  name: string
): Promise<DeployTokenCreatedRead> {
  const res = await apiFetch<{ data: DeployTokenCreatedRead }>(
    `/projects/${projectId}/deploy-tokens`,
    { method: "POST", body: { name } }
  );
  return res.data;
}

export async function revokeDeployToken(projectId: string, tokenId: string): Promise<void> {
  await apiFetch<void>(`/projects/${projectId}/deploy-tokens/${tokenId}`, { method: "DELETE" });
}

export const projectMaintenanceWindowsQueryOptions = (projectId: string) =>
  queryOptions({
    queryKey: projectKeys.maintenanceWindows(projectId),
    queryFn: () =>
      apiFetch<{ data: MaintenanceWindowRead[] }>(
        `/projects/${projectId}/maintenance-windows`
      ).then((r) => r.data),
  });

export async function createMaintenanceWindow(
  projectId: string,
  input: MaintenanceWindowCreateInput
): Promise<MaintenanceWindowRead> {
  const res = await apiFetch<{ data: MaintenanceWindowRead }>(
    `/projects/${projectId}/maintenance-windows`,
    { method: "POST", body: input }
  );
  return res.data;
}

export async function deleteMaintenanceWindow(projectId: string, windowId: string): Promise<void> {
  await apiFetch<void>(`/projects/${projectId}/maintenance-windows/${windowId}`, {
    method: "DELETE",
  });
}
