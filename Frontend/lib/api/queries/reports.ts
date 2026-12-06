import { queryOptions } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";

export type ReportRead = components["schemas"]["ReportRead"];
export type ReportCreateRequest = components["schemas"]["ReportCreateRequest"];
export type ReportPreviewRead = components["schemas"]["ReportPreviewRead"];
export type ReportType = components["schemas"]["ReportType"];
export type ReportFormat = components["schemas"]["ReportFormat"];

export const reportKeys = {
  projectList: (projectId: string) => ["project", projectId, "reports"] as const,
  detail: (reportId: string) => ["report", reportId] as const,
  preview: (reportId: string) => ["report", reportId, "preview"] as const,
};

export const projectReportsQueryOptions = (projectId: string) =>
  queryOptions({
    queryKey: reportKeys.projectList(projectId),
    queryFn: () =>
      apiFetch<{ data: ReportRead[] }>(`/projects/${projectId}/reports`).then((r) => r.data),
    refetchInterval: (query) => {
      const rows = query.state.data ?? [];
      return rows.some((r) => r.status === "queued" || r.status === "running") ? 3_000 : false;
    },
  });

export const reportDetailQueryOptions = (reportId: string) =>
  queryOptions({
    queryKey: reportKeys.detail(reportId),
    queryFn: () => apiFetch<{ data: ReportRead }>(`/reports/${reportId}`).then((r) => r.data),
  });

export const reportPreviewQueryOptions = (reportId: string) =>
  queryOptions({
    queryKey: reportKeys.preview(reportId),
    queryFn: () =>
      apiFetch<{ data: ReportPreviewRead }>(`/reports/${reportId}/preview`).then((r) => r.data),
  });

export async function createProjectReport(
  projectId: string,
  payload: ReportCreateRequest
): Promise<ReportRead> {
  const res = await apiFetch<{ data: ReportRead }>(`/projects/${projectId}/reports`, {
    method: "POST",
    body: payload,
  });
  return res.data;
}

export function getReportDownloadUrl(reportId: string): string {
  return `/api/v1/reports/${reportId}/download`;
}
