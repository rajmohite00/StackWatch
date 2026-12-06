import { queryOptions } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";

export type UserRead = components["schemas"]["UserRead"];
export type OrgWithRoleRead = components["schemas"]["OrgWithRoleRead"];
export type AuthMeRead = components["schemas"]["AuthMeRead"];
export type SessionRead = components["schemas"]["SessionRead"];
export type SignupInput = components["schemas"]["SignupRequest"];
export type LoginInput = components["schemas"]["LoginRequest"];
export type LoginResponse = components["schemas"]["LoginResponse"];
export type TotpStatusRead = components["schemas"]["TotpStatusRead"];
export type TotpSetupResponse = components["schemas"]["TotpSetupResponse"];
export type TotpConfirmResponse = components["schemas"]["TotpConfirmResponse"];
export type TotpRecoveryCodesResponse = components["schemas"]["TotpRecoveryCodesResponse"];

export const authKeys = {
  me: ["auth", "me"] as const,
  sessions: ["users", "me", "sessions"] as const,
  totpStatus: ["users", "me", "2fa"] as const,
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

export const totpStatusQueryOptions = () =>
  queryOptions({
    queryKey: authKeys.totpStatus,
    queryFn: () => apiFetch<{ data: TotpStatusRead }>("/users/me/2fa").then((res) => res.data),
  });

export async function login(input: LoginInput): Promise<LoginResponse> {
  const res = await apiFetch<{ data: LoginResponse }>("/auth/login", { method: "POST", body: input });
  return res.data;
}

export async function verifyTwoFactorLogin(
  challengeToken: string,
  code: string
): Promise<UserRead> {
  const res = await apiFetch<{ data: UserRead }>("/auth/2fa/verify", {
    method: "POST",
    body: { challenge_token: challengeToken, code },
  });
  return res.data;
}

export async function setupTotp(currentPassword: string): Promise<TotpSetupResponse> {
  const res = await apiFetch<{ data: TotpSetupResponse }>("/users/me/2fa/setup", {
    method: "POST",
    body: { current_password: currentPassword },
  });
  return res.data;
}

export async function confirmTotp(code: string): Promise<TotpConfirmResponse> {
  const res = await apiFetch<{ data: TotpConfirmResponse }>("/users/me/2fa/confirm", {
    method: "POST",
    body: { code },
  });
  return res.data;
}

export async function regenerateRecoveryCodes(
  currentPassword: string
): Promise<TotpRecoveryCodesResponse> {
  const res = await apiFetch<{ data: TotpRecoveryCodesResponse }>(
    "/users/me/2fa/recovery-codes",
    {
      method: "POST",
      body: { current_password: currentPassword },
    }
  );
  return res.data;
}

export async function disableTotp(currentPassword: string, code: string): Promise<void> {
  await apiFetch<void>("/users/me/2fa", {
    method: "DELETE",
    body: { current_password: currentPassword, code },
  });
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
