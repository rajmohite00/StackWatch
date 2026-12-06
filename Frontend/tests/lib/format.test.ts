import { describe, expect, it, vi, beforeEach } from "vitest";
import { apiFetch } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";

describe("apiFetch", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    document.cookie = "sw_csrf=csrf-test-token";
  });

  it("attaches X-CSRF-Token on unsafe methods and parses JSON data", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ status: "ok" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
    );
    vi.stubGlobal("fetch", fetchMock);

    const res = await apiFetch<{ status: string }>("/meta", {
      method: "POST",
      body: { ping: true },
    });

    expect(res).toEqual({ status: "ok" });
    const [, init] = fetchMock.mock.calls[0];
    const headers = init.headers as Headers;
    expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
    expect(headers.get("Content-Type")).toBe("application/json");
  });

  it("maps standard API error envelopes to ApiError", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            error: {
              code: "blocked_target",
              message: "Blocked URL",
              details: null,
              request_id: "req_123",
            },
          }),
          {
            status: 422,
            headers: { "Content-Type": "application/json" },
          }
        )
      )
    );

    await expect(apiFetch("/monitors")).rejects.toMatchObject({
      name: "ApiError",
      status: 422,
      code: "blocked_target",
      requestId: "req_123",
    } satisfies Partial<ApiError>);
  });
});
