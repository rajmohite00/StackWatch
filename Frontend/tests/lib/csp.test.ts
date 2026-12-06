import { describe, expect, it } from "vitest";
import { buildContentSecurityPolicy } from "@/lib/security/csp";

describe("buildContentSecurityPolicy", () => {
  it("builds strict production CSP with per-request nonce and no unsafe-eval", () => {
    const csp = buildContentSecurityPolicy("abc123nonce==", true);
    expect(csp).toContain("default-src 'self'");
    expect(csp).toContain("script-src 'self' 'nonce-abc123nonce=='");
    expect(csp).not.toContain("'unsafe-eval'");
    expect(csp).toContain("frame-ancestors 'none'");
    expect(csp).toContain("form-action 'self' https://github.com");
  });

  it("allows unsafe-eval only in non-production development mode", () => {
    const devCsp = buildContentSecurityPolicy("devnonce==", false);
    expect(devCsp).toContain("script-src 'self' 'nonce-devnonce==' 'unsafe-eval'");
  });
});
