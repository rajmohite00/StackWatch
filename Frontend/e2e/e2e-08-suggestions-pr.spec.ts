import { expect, test } from "@playwright/test";
import { loginAsDemoUser } from "./fixtures";

test.describe("E2E-08 Code Access and Suggestions", () => {
  test("displays GitHub repository connection and code access controls in project settings", async ({
    page,
  }) => {
    const orgSlug = await loginAsDemoUser(page);
    await page.goto(`/o/${orgSlug}/projects`);
    const projectLink = page.locator(`a[href^="/o/${orgSlug}/projects/"]:not([href$="/new"])`).first();
    const projectHref = await projectLink.getAttribute("href");
    if (!projectHref) {
      throw new Error("Expected at least one seeded project link.");
    }

    await page.goto(`${projectHref}/settings`);
    await expect(page.getByText(/GitHub repository & deployment source/i)).toBeVisible();
    await expect(page.getByText("Source code access")).toBeVisible();
  });
});
