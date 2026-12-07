import { expect, test } from "@playwright/test";
import { loginAsDemoUser } from "./fixtures";

test.describe("E2E-05 GitHub integrations and deployments", () => {
  test("renders integrations and project deployments views", async ({ page }) => {
    const orgSlug = await loginAsDemoUser(page);
    await page.goto(`/o/${orgSlug}/integrations`);
    await expect(page.getByRole("heading", { name: /Integrations/i })).toBeVisible();

    await page.goto(`/o/${orgSlug}/projects`);
    const projectLink = page.locator(`a[href^="/o/${orgSlug}/projects/"]:not([href$="/new"])`).first();
    const projectHref = await projectLink.getAttribute("href");
    if (projectHref) {
      await page.goto(`${projectHref}/deployments`);
      await expect(page.getByRole("heading", { name: /Deployments/i })).toBeVisible();
    }
  });
});
