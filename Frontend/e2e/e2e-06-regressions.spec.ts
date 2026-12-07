import { expect, test } from "@playwright/test";
import { expectNoSeriousA11yViolations, loginAsDemoUser } from "./fixtures";

test.describe("E2E-06 Project Settings: Status, Maintenance, and Regression Thresholds", () => {
  test("@smoke displays project maintenance windows and regression threshold settings", async ({
    page,
  }) => {
    const orgSlug = await loginAsDemoUser(page);
    await page.goto(`/o/${orgSlug}/projects`);
    const projectLink = page.locator(`a[href^="/o/${orgSlug}/projects/"]:not([href$="/new"])`).first();
    const projectHref = await projectLink.getAttribute("href");
    if (!projectHref) {
      throw new Error("Expected at least one project link.");
    }

    await page.goto(`${projectHref}/settings`);
    await expect(page.getByText("Public status page")).toBeVisible();
    await expect(page.getByText("Maintenance windows")).toBeVisible();
    await expect(page.getByText("Regression thresholds")).toBeVisible();
    await expectNoSeriousA11yViolations(page);
  });
});
