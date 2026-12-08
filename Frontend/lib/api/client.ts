import { ApiError, type ApiErrorBody } from "./errors";

const UNSAFE_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

/**
 * Render's free tier puts the backend to sleep after ~15 min without traffic.
 * The first request after that can take 30-60s while it boots, and Vercel's proxy
 * answers 502/503/504 (an HTML page, not JSON) in the meantime. Safe GET requests
 * from the browser are retried with backoff instead of failing immediately.
 */
const RETRYABLE_STATUS = new Set([502, 503, 504]);
const RETRY_DELAYS_MS = [2_000, 4_000, 8_000, 12_000];
const BACKEND_WAKING_MESSAGE =
  "The StackWatch server is starting up (it sleeps when idle on the free plan). Please wait a few seconds and try again.";

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function fetchWithRetry(url: string, init: RequestInit, maxRetries: number): Promise<Response> {
  for (let attempt = 0; ; attempt += 1) {
    let response: Response;
    try {
      response = await fetch(url, init);
    } catch (networkError) {
      if (init.signal?.aborted) {
        throw networkError;
      }
      if (attempt < maxRetries) {
        await sleep(RETRY_DELAYS_MS[attempt]);
        continue;
      }
      throw new ApiError({ status: 0, code: "network_error", message: BACKEND_WAKING_MESSAGE });
    }
    const isJson = (response.headers.get("Content-Type") || "").includes("application/json");
    if (attempt < maxRetries && RETRYABLE_STATUS.has(response.status) && !isJson) {
      await sleep(RETRY_DELAYS_MS[attempt]);
      continue;
    }
    return response;
  }
}

/**
 * In the browser we call the API on the SAME origin (`/api/v1/...` on Vercel).
 * next.config.ts rewrites those paths to the Render backend.
 *
 * Why: when the browser talked to onrender.com directly, the auth cookies
 * (sw_session, sw_csrf) were stored on onrender.com. Then
 *  - middleware.ts (runs on vercel.app) never saw sw_session → bounced back to /login,
 *  - readCookie("sw_csrf") could not read the CSRF cookie → POSTs failed with 403.
 * Through the proxy the cookies become first-party on the Vercel domain.
 */
const SERVER_API_BASE_URL = (
  process.env.API_INTERNAL_URL ||
  process.env.NEXT_PUBLIC_API_URL ||
  "https://stackwatch-api.onrender.com"
).replace(/\/+$/, "");

function apiBaseUrl(): string {
  return typeof window === "undefined" ? SERVER_API_BASE_URL : "";
}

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
  const url = `${apiBaseUrl()}${basePath}`;

  const init: RequestInit = {
    ...options,
    method,
    headers,
    credentials: "include",
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  };
  // Only idempotent requests, only in the browser (server-side renders have short time limits).
  const canRetry = typeof window !== "undefined" && (method === "GET" || method === "HEAD");

  const response = await fetchWithRetry(url, init, canRetry ? RETRY_DELAYS_MS.length : 0);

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
        ? BACKEND_WAKING_MESSAGE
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
