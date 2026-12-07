import { expect, test } from "@playwright/test";
import { expectNoSeriousA11yViolations, loginAsDemoUser } from "./fixtures";

test.describe("E2E-04 Incidents list and detail", () => {
  test("@smoke renders incidents dashboard and timeline cleanly", async ({ page }) => {
    const orgSlug = await loginAsDemoUser(page);
    await page.goto(`/o/${orgSlug}/incidents`);
    await expect(page.getByRole("heading", { name: "Incidents" })).toBeVisible();
    await expectNoSeriousA11yViolations(page);

    const firstIncident = page.locator(`a[href^="/o/${orgSlug}/incidents/"]`).first();
    if ((await firstIncident.count()) > 0) {
      await firstIncident.click();
      await page.waitForURL(new RegExp(`/o/${orgSlug}/incidents/`));
      await expect(page.getByText(/Timeline/i).first()).toBeVisible({ timeout: 10_000 });
      await expectNoSeriousA11yViolations(page);
    }
  });
});
