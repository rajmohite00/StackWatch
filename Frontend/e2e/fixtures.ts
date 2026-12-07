import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

export const DEMO_EMAIL = process.env.E2E_EMAIL || "admin@stackwatch.local";
export const DEMO_PASSWORD = process.env.E2E_PASSWORD || "change-me-locally";

export async function loginAsDemoUser(page: Page): Promise<string> {
  await page.goto("/login");
  await page.getByLabel("Email").fill(DEMO_EMAIL);
  await page.getByLabel("Password").fill(DEMO_PASSWORD);
  await page.getByRole("button", { name: /Sign in/i }).click();
  await page.waitForURL(/\/o\/[^/]+/, { timeout: 20_000 });
  const match = page.url().match(/\/o\/([^/?#]+)/);
  if (!match?.[1]) {
    throw new Error(`Expected /o/<orgSlug> URL after login, got ${page.url()}`);
  }
  return match[1];
}

export async function expectNoSeriousA11yViolations(page: Page): Promise<void> {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa"])
    .analyze();
  const severe = results.violations.filter(
    (v) => v.impact === "critical" || v.impact === "serious"
  );
  expect(severe, JSON.stringify(severe, null, 2)).toEqual([]);
}
