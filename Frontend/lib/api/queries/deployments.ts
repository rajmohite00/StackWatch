import { queryOptions } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";

export type DeploymentRead = components["schemas"]["DeploymentRead"];
export type DeploymentStatus = components["schemas"]["DeploymentStatus"];
export type DeploymentSource = components["schemas"]["DeploymentSource"];
export type DeploymentComparisonRead = components["schemas"]["DeploymentComparisonRead"];
export type ComparisonPhase = components["schemas"]["ComparisonPhase"];
export type ComparisonVerdict = components["schemas"]["ComparisonVerdict"];
export type MonitorBaselineRead = components["schemas"]["MonitorBaselineRead"];

export type DeploymentFilterParams = {
  status?: DeploymentStatus | "";
  cursor?: string | null;
  limit?: number;
};

export const deploymentKeys = {
  projectList: (projectId: string, filterKey: string) =>
    ["project", projectId, "deployments", filterKey] as const,
  detail: (deploymentId: string) => ["deployment", deploymentId] as const,
  comparisons: (deploymentId: string) => ["deployment", deploymentId, "comparisons"] as const,
};

export const projectDeploymentsQueryOptions = (
  projectId: string,
  params: DeploymentFilterParams = {}
) => {
  const qs = new URLSearchParams();
  if (params.status) qs.set("status", params.status);
  if (params.cursor) qs.set("cursor", params.cursor);
  if (params.limit) qs.set("limit", String(params.limit));
  const queryStr = qs.toString();

  return queryOptions({
    queryKey: deploymentKeys.projectList(projectId, queryStr),
    queryFn: () =>
      apiFetch<{ data: DeploymentRead[]; next_cursor: string | null }>(
        `/projects/${projectId}/deployments${queryStr ? `?${queryStr}` : ""}`
      ),
    refetchInterval: 30_000,
  });
};

export const deploymentDetailQueryOptions = (deploymentId: string) =>
  queryOptions({
    queryKey: deploymentKeys.detail(deploymentId),
    queryFn: () =>
      apiFetch<{ data: DeploymentRead }>(`/deployments/${deploymentId}`).then((r) => r.data),
    refetchInterval: 30_000,
  });

export const deploymentComparisonsQueryOptions = (deploymentId: string) =>
  queryOptions({
    queryKey: deploymentKeys.comparisons(deploymentId),
    queryFn: () =>
      apiFetch<{ data: DeploymentComparisonRead[] }>(
        `/deployments/${deploymentId}/comparisons`
      ).then((r) => r.data),
    refetchInterval: 30_000,
  });
