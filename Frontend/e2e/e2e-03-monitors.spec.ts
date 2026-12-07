import { expect, test } from "@playwright/test";
import { expectNoSeriousA11yViolations, loginAsDemoUser } from "./fixtures";

test.describe("E2E-03 Monitors and SSRF validation", () => {
  test("@smoke opens monitor creation form, bulk scan dialog, and blocks private SSRF target URL", async ({
    page,
  }) => {
    const orgSlug = await loginAsDemoUser(page);
    await page.goto(`/o/${orgSlug}/projects`);
    const projectLink = page.locator(`a[href^="/o/${orgSlug}/projects/"]:not([href$="/new"])`).first();
    await expect(projectLink).toBeVisible();
    const projectHref = await projectLink.getAttribute("href");
    if (!projectHref) {
      throw new Error("Expected at least one seeded project link.");
    }

    await page.goto(`${projectHref}/monitors`, { waitUntil: "domcontentloaded" });
    await page.getByRole("button", { name: /Scan & add multiple/i }).click();
    await expect(page.getByRole("heading", { name: /Scan website/i })).toBeVisible();
    await page.getByRole("button", { name: /Paste URLs/i }).click();
    await page
      .getByLabel(/URLs \(one per line/i)
      .fill("https://example.com/\nhttps://example.com/pricing");
    await page.getByRole("button", { name: /Load URLs/i }).click();
    await expect(page.getByRole("button", { name: /Create 2 monitors/i })).toBeVisible();
    await expectNoSeriousA11yViolations(page);
    await page.getByRole("button", { name: "Cancel" }).click();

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
