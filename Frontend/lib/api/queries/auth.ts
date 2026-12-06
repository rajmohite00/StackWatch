import { queryOptions } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";

export type UserRead = components["schemas"]["UserRead"];
export type OrgWithRoleRead = components["schemas"]["OrgWithRoleRead"];
export type AuthMeRead = components["schemas"]["AuthMeRead"];
export type SessionRead = components["schemas"]["SessionRead"];
export type SignupInput = components["schemas"]["SignupRequest"];
export type LoginInput = components["schemas"]["LoginRequest"];

export const authKeys = {
  me: ["auth", "me"] as const,
  sessions: ["users", "me", "sessions"] as const,
};

export const authMeQueryOptions = () =>
  queryOptions({
    queryKey: authKeys.me,
    queryFn: () => apiFetch<{ data: AuthMeRead }>("/auth/me").then((res) => res.data),
  });

export const sessionsQueryOptions = () =>
  queryOptions({
    queryKey: authKeys.sessions,
    queryFn: () => apiFetch<{ data: SessionRead[] }>("/users/me/sessions").then((res) => res.data),
  });

export async function login(input: LoginInput): Promise<UserRead> {
  const res = await apiFetch<{ data: UserRead }>("/auth/login", { method: "POST", body: input });
  return res.data;
}

export async function signup(input: SignupInput): Promise<UserRead> {
  const res = await apiFetch<{ data: UserRead }>("/auth/signup", { method: "POST", body: input });
  return res.data;
}

export async function logout(): Promise<void> {
  await apiFetch<void>("/auth/logout", { method: "POST" });
}

export async function verifyEmail(token: string): Promise<void> {
  await apiFetch<void>("/auth/verify-email", { method: "POST", body: { token } });
}

export async function resendVerification(): Promise<void> {
  await apiFetch<void>("/auth/resend-verification", { method: "POST" });
}

export async function forgotPassword(email: string): Promise<void> {
  await apiFetch<void>("/auth/forgot-password", { method: "POST", body: { email } });
}

export async function resetPassword(token: string, newPassword: string): Promise<void> {
  await apiFetch<void>("/auth/reset-password", {
    method: "POST",
    body: { token, new_password: newPassword },
  });
}

export async function updateProfile(fullName: string): Promise<UserRead> {
  const res = await apiFetch<{ data: UserRead }>("/users/me", {
    method: "PATCH",
    body: { full_name: fullName },
  });
  return res.data;
}

export async function changePassword(
  currentPassword: string,
  newPassword: string
): Promise<void> {
  await apiFetch<void>("/users/me/password", {
    method: "POST",
    body: { current_password: currentPassword, new_password: newPassword },
  });
}

export async function revokeSession(sessionId: string): Promise<void> {
  await apiFetch<void>(`/users/me/sessions/${sessionId}`, { method: "DELETE" });
}

export async function deleteAccount(password: string): Promise<void> {
  await apiFetch<void>("/users/me", { method: "DELETE", body: { password } });
}
