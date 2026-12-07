import { expect, test } from "@playwright/test";
import { expectNoSeriousA11yViolations, loginAsDemoUser } from "./fixtures";

test.describe("E2E-01 Landing, Sign-In, Overview", () => {
  test("@smoke renders home links and authenticated workspace overview", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "StackWatch" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/login");
    await expect(page.getByRole("link", { name: "Create account" })).toHaveAttribute("href", "/signup");
    await expectNoSeriousA11yViolations(page);

    const orgSlug = await loginAsDemoUser(page);
    await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
    await expect(page.getByText("Projects operational")).toBeVisible();
    await expect(page.getByRole("link", { name: /Create project/i }).first()).toHaveAttribute(
      "href",
      `/o/${orgSlug}/projects/new`
    );
    await expectNoSeriousA11yViolations(page);
  });
});
