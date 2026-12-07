import { queryOptions } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";

export type OrganizationRead = components["schemas"]["OrganizationRead"];
export type OrgWithRoleRead = components["schemas"]["OrgWithRoleRead"];
export type MembershipRead = components["schemas"]["MembershipRead"];
export type InvitationRead = components["schemas"]["InvitationRead"];
export type MembershipRole = components["schemas"]["MembershipRole"];
export type PlanTier = components["schemas"]["PlanTier"];
export type OrganizationBillingRead = components["schemas"]["OrganizationBillingRead"];
export type BillingPlanUpdateRequest = components["schemas"]["BillingPlanUpdateRequest"];

export const orgKeys = {
  list: ["organizations"] as const,
  detail: (orgId: string) => ["org", orgId] as const,
  members: (orgId: string) => ["org", orgId, "members"] as const,
  invitations: (orgId: string) => ["org", orgId, "invitations"] as const,
  billing: (orgId: string) => ["org", orgId, "billing"] as const,
};

export const orgListQueryOptions = () =>
  queryOptions({
    queryKey: orgKeys.list,
    queryFn: () => apiFetch<{ data: OrgWithRoleRead[] }>("/organizations").then((r) => r.data),
  });

export const orgMembersQueryOptions = (orgId: string) =>
  queryOptions({
    queryKey: orgKeys.members(orgId),
    queryFn: () =>
      apiFetch<{ data: MembershipRead[] }>(`/organizations/${orgId}/members`).then((r) => r.data),
  });

export const orgInvitationsQueryOptions = (orgId: string) =>
  queryOptions({
    queryKey: orgKeys.invitations(orgId),
    queryFn: () =>
      apiFetch<{ data: InvitationRead[] }>(`/organizations/${orgId}/invitations`).then(
        (r) => r.data
      ),
  });

export async function createOrganization(name: string, slug: string): Promise<OrganizationRead> {
  const res = await apiFetch<{ data: OrganizationRead }>("/organizations", {
    method: "POST",
    body: { name, slug },
  });
  return res.data;
}

export async function updateOrganization(
  orgId: string,
  payload: { name?: string; slug?: string }
): Promise<OrganizationRead> {
  const res = await apiFetch<{ data: OrganizationRead }>(`/organizations/${orgId}`, {
    method: "PATCH",
    body: payload,
  });
  return res.data;
}

export async function deleteOrganization(orgId: string, confirmSlug: string): Promise<void> {
  await apiFetch<void>(`/organizations/${orgId}`, {
    method: "DELETE",
    body: { confirm_slug: confirmSlug },
  });
}

export async function inviteMember(
  orgId: string,
  email: string,
  role: MembershipRole
): Promise<InvitationRead> {
  const res = await apiFetch<{ data: InvitationRead }>(`/organizations/${orgId}/invitations`, {
    method: "POST",
    body: { email, role },
  });
  return res.data;
}

export async function revokeInvitation(invitationId: string): Promise<void> {
  await apiFetch<void>(`/invitations/${invitationId}`, { method: "DELETE" });
}

export async function acceptInvitation(token: string): Promise<OrgWithRoleRead> {
  const res = await apiFetch<{ data: OrgWithRoleRead }>("/invitations/accept", {
    method: "POST",
    body: { token },
  });
  return res.data;
}

export async function updateMemberRole(
  orgId: string,
  membershipId: string,
  role: MembershipRole
): Promise<MembershipRead> {
  const res = await apiFetch<{ data: MembershipRead }>(
    `/organizations/${orgId}/members/${membershipId}`,
    { method: "PATCH", body: { role } }
  );
  return res.data;
}

export async function removeMember(orgId: string, membershipId: string): Promise<void> {
  await apiFetch<void>(`/organizations/${orgId}/members/${membershipId}`, {
    method: "DELETE",
  });
}

export const orgBillingQueryOptions = (orgId: string) =>
  queryOptions({
    queryKey: orgKeys.billing(orgId),
    queryFn: () =>
      apiFetch<{ data: OrganizationBillingRead }>(`/organizations/${orgId}/billing`).then(
        (r) => r.data
      ),
  });

export async function updateOrganizationPlan(
  orgId: string,
  payload: BillingPlanUpdateRequest
): Promise<OrganizationBillingRead> {
  const res = await apiFetch<{ data: OrganizationBillingRead }>(
    `/organizations/${orgId}/billing/plan`,
    {
      method: "PUT",
      body: payload,
    }
  );
  return res.data;
}
