import { ApiError, type ApiErrorBody } from "./errors";

const UNSAFE_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);
const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "https://stackwatch-api-vp3h.onrender.com";

function readCookie(name: string): string | null {
  if (typeof document === "undefined") {
    return null;
  }
  const match = document.cookie
    .split("; ")
    .find((entry) => entry.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.split("=").slice(1).join("=")) : null;
}

export type ApiRequestOptions = Omit<RequestInit, "body"> & {
  body?: unknown;
};

export async function apiFetch<T>(path: string, options: ApiRequestOptions = {}): Promise<T> {
  const method = (options.method || "GET").toUpperCase();
  const headers = new Headers(options.headers);

  if (options.body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  if (UNSAFE_METHODS.has(method)) {
    const csrf = readCookie("sw_csrf");
    if (csrf) {
      headers.set("X-CSRF-Token", csrf);
    }
  }

  const basePath = path.startsWith("/api/") ? path : `/api/v1${path.startsWith("/") ? path : `/${path}`}`;
  const url = `${API_BASE_URL}${basePath}`;

  const response = await fetch(url, {
    ...options,
    method,
    headers,
    credentials: "include",
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });

  if (response.status === 204) {
    return undefined as T;
  }

  const contentType = response.headers.get("Content-Type") || "";
  const isJson = contentType.includes("application/json");
  const payload = isJson ? ((await response.json()) as unknown) : null;

  if (!response.ok) {
    const errPayload = payload as Partial<ApiErrorBody> | null;
    const fallbackMessage =
      !isJson && response.status >= 500
        ? "Backend API is unavailable. Ensure FastAPI, PostgreSQL, and Redis are running."
        : `Request failed with status ${response.status}`;
    throw new ApiError({
      status: response.status,
      code: errPayload?.error?.code || "http_error",
      message: errPayload?.error?.message || fallbackMessage,
      details: errPayload?.error?.details ?? null,
      requestId: errPayload?.error?.request_id ?? response.headers.get("X-Request-ID"),
    });
  }

  return payload as T;
}
