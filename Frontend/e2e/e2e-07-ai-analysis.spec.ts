import { expect, test } from "@playwright/test";
import { loginAsDemoUser } from "./fixtures";

test.describe("E2E-07 AI Incident Analysis", () => {
  test("displays AI Root Cause Analysis section on incident detail pages", async ({ page }) => {
    const orgSlug = await loginAsDemoUser(page);
    await page.goto(`/o/${orgSlug}/incidents`);
    const firstIncident = page.locator(`a[href^="/o/${orgSlug}/incidents/"]`).first();
    if ((await firstIncident.count()) === 0) {
      await expect(page.getByRole("heading", { name: "Incidents" })).toBeVisible();
      return;
    }

    await firstIncident.click();
    await page.waitForURL(new RegExp(`/o/${orgSlug}/incidents/`));
    await expect(page.getByText(/AI analysis|Root cause/i).first()).toBeVisible({
      timeout: 10_000,
    });
  });
});
