export type OrgRole = "owner" | "admin" | "member" | "viewer";

export type Capability =
  | "view_workspace"
  | "manage_monitors"
  | "manage_incidents"
  | "run_ai"
  | "generate_suggestions"
  | "approve_pr"
  | "manage_integrations"
  | "manage_code_access"
  | "manage_notifications"
  | "manage_deploy_tokens"
  | "manage_members"
  | "view_audit_log"
  | "manage_org_owner";

const ROLE_ORDER: Record<OrgRole, number> = {
  viewer: 1,
  member: 2,
  admin: 3,
  owner: 4,
};

const CAPABILITY_MIN_ROLE: Record<Capability, OrgRole> = {
  view_workspace: "viewer",
  manage_monitors: "member",
  manage_incidents: "member",
  run_ai: "member",
  generate_suggestions: "member",
  approve_pr: "admin",
  manage_integrations: "admin",
  manage_code_access: "admin",
  manage_notifications: "admin",
  manage_deploy_tokens: "admin",
  manage_members: "admin",
  view_audit_log: "admin",
  manage_org_owner: "owner",
};

export function hasMinRole(role: OrgRole, minRole: OrgRole): boolean {
  return ROLE_ORDER[role] >= ROLE_ORDER[minRole];
}

export function can(role: OrgRole | null | undefined, capability: Capability): boolean {
  if (!role) {
    return false;
  }
  return hasMinRole(role, CAPABILITY_MIN_ROLE[capability]);
}
