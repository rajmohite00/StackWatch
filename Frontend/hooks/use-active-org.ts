"use client";

import { useParams } from "next/navigation";
import { useCurrentUser } from "@/hooks/use-current-user";

export function useActiveOrg() {
  const params = useParams<{ orgSlug?: string }>();
  const { organizations, isLoading, error } = useCurrentUser();
  const activeOrg =
    organizations.find((org) => org.slug === params?.orgSlug) ?? organizations[0] ?? null;

  return {
    org: activeOrg,
    orgSlug: params?.orgSlug ?? activeOrg?.slug ?? "",
    isLoading,
    error,
  };
}
