"use client";

import { useQuery } from "@tanstack/react-query";
import { authMeQueryOptions } from "@/lib/api/queries/auth";

export function useCurrentUser() {
  const query = useQuery(authMeQueryOptions());
  return {
    ...query,
    user: query.data?.user ?? null,
    organizations: query.data?.organizations ?? [],
  };
}
