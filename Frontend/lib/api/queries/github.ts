import { queryOptions } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";

export type GithubAppKind = components["schemas"]["GithubAppKind"];
export type CodeAccessScope = components["schemas"]["CodeAccessScope"];
export type CodeAccessGrantRead = components["schemas"]["CodeAccessGrantRead"];
export type CodeAccessGrantRequest = components["schemas"]["CodeAccessGrantRequest"];
export type GithubInstallationRead = components["schemas"]["GithubInstallationRead"];
export type RepositoryRead = components["schemas"]["RepositoryRead"];
export type ConnectRepositoryInput = components["schemas"]["ConnectRepositoryRequest"];
export type ProjectRead = components["schemas"]["ProjectRead"];

export const githubKeys = {
  installations: (orgId: string) => ["org", orgId, "github", "installations"] as const,
  repositories: (installationId: string) =>
    ["github", "installation", installationId, "repositories"] as const,
};

export const githubInstallationsQueryOptions = (orgId: string) =>
  queryOptions({
    queryKey: githubKeys.installations(orgId),
    queryFn: () =>
      apiFetch<{ data: GithubInstallationRead[] }>(
        `/organizations/${orgId}/github/installations`
      ).then((r) => r.data),
  });

export const installationRepositoriesQueryOptions = (installationId: string) =>
  queryOptions({
    queryKey: githubKeys.repositories(installationId),
    queryFn: () =>
      apiFetch<{ data: RepositoryRead[] }>(
        `/github/installations/${installationId}/repositories`
      ).then((r) => r.data),
  });

export async function getGithubInstallUrl(
  orgId: string,
  app: GithubAppKind = "core"
): Promise<string> {
  const qs = new URLSearchParams({ organization_id: orgId, app });
  const res = await apiFetch<{ data: { url: string } }>(`/github/install-url?${qs.toString()}`);
  return res.data.url;
}

export async function syncGithubInstallation(installationId: string): Promise<void> {
  await apiFetch<{ data: { queued: boolean } }>(
    `/github/installations/${installationId}/sync`,
    { method: "POST" }
  );
}

export async function disconnectGithubInstallation(installationId: string): Promise<void> {
  await apiFetch<void>(`/github/installations/${installationId}`, {
    method: "DELETE",
  });
}

export async function connectProjectRepository(
  projectId: string,
  input: ConnectRepositoryInput
): Promise<ProjectRead> {
  const res = await apiFetch<{ data: ProjectRead }>(`/projects/${projectId}/repository`, {
    method: "PUT",
    body: input,
  });
  return res.data;
}

export async function disconnectProjectRepository(projectId: string): Promise<void> {
  await apiFetch<void>(`/projects/${projectId}/repository`, {
    method: "DELETE",
  });
}

export async function grantProjectCodeAccess(
  projectId: string,
  input: CodeAccessGrantRequest
): Promise<CodeAccessGrantRead> {
  const res = await apiFetch<{ data: CodeAccessGrantRead }>(
    `/projects/${projectId}/code-access`,
    {
      method: "PUT",
      body: input,
    }
  );
  return res.data;
}

export async function revokeProjectCodeAccess(projectId: string): Promise<void> {
  await apiFetch<void>(`/projects/${projectId}/code-access`, {
    method: "DELETE",
  });
}
