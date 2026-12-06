import { queryOptions } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";

export type AuditLogRead = components["schemas"]["AuditLogRead"];
export type AuditActorRead = components["schemas"]["AuditActorRead"];

export type AuditLogFilters = {
  action?: string;
  actor_user_id?: string;
  from?: string;
  to?: string;
  cursor?: string | null;
  limit?: number;
};

export const auditKeys = {
  list: (orgId: string, filters?: AuditLogFilters) =>
    ["org", orgId, "audit-logs", filters ?? {}] as const,
};

export const auditLogsQueryOptions = (orgId: string, filters: AuditLogFilters = {}) =>
  queryOptions({
    queryKey: auditKeys.list(orgId, filters),
    queryFn: () => {
      const qs = new URLSearchParams();
      if (filters.action) qs.set("action", filters.action);
      if (filters.actor_user_id) qs.set("actor_user_id", filters.actor_user_id);
      if (filters.from) qs.set("from", filters.from);
      if (filters.to) qs.set("to", filters.to);
      if (filters.cursor) qs.set("cursor", filters.cursor);
      qs.set("limit", String(filters.limit ?? 25));
      return apiFetch<{ data: AuditLogRead[]; next_cursor?: string | null }>(
        `/organizations/${orgId}/audit-logs?${qs.toString()}`
      );
    },
  });
