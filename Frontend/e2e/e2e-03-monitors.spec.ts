import { expect, test } from "@playwright/test";
import { loginAsDemoUser } from "./fixtures";

test.describe("E2E-03 Monitors and SSRF validation", () => {
  test("@smoke opens monitor creation form and blocks private SSRF target URL", async ({ page }) => {
    const orgSlug = await loginAsDemoUser(page);
    await page.goto(`/o/${orgSlug}/projects`);
    const projectLink = page.locator(`a[href^="/o/${orgSlug}/projects/"]:not([href$="/new"])`).first();
    await expect(projectLink).toBeVisible();
    const projectHref = await projectLink.getAttribute("href");
    if (!projectHref) {
      throw new Error("Expected at least one seeded project link.");
    }

    await page.goto(`${projectHref}/monitors/new`, { waitUntil: "domcontentloaded" });
    await expect(page.getByRole("heading", { name: /Create monitor/i })).toBeVisible();
    await page.getByLabel("Monitor name").fill("SSRF Guard Probe");
    const urlInput = page.getByLabel("URL");
    await urlInput.fill("http://169.254.169.254/latest/meta-data/");
    await urlInput.press("Enter");
    await expect(page.locator('form p[role="alert"]')).toContainText(
      /private|blocked|internal|valid/i,
      { timeout: 15_000 }
    );
  });
});
