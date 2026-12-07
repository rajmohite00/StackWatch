import type { FullConfig } from "@playwright/test";

export default async function globalSetup(config: FullConfig) {
  const baseUrl = config.projects[0]?.use?.baseURL || "http://localhost:3000";
  const deadline = Date.now() + 20_000;
  let lastError = "unknown error";

  while (Date.now() < deadline) {
    try {
      const res = await fetch(`${baseUrl}/api/v1/health/ready`);
      if (res.ok) {
        return;
      }
      lastError = `HTTP ${res.status}`;
    } catch (err) {
      lastError = err instanceof Error ? err.message : String(err);
    }
    await new Promise((r) => setTimeout(r, 500));
  }

  throw new Error(`E2E stack readiness check failed at ${baseUrl}/api/v1/health/ready: ${lastError}`);
}
