import { expect, test } from "@playwright/test";
import { DEMO_EMAIL, expectNoSeriousA11yViolations, loginAsDemoUser } from "./fixtures";

test.describe("E2E-02 Auth, Theme, and Sessions", () => {
  test("@smoke rejects invalid password and supports dark theme & session views", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Email").fill(DEMO_EMAIL);
    await page.getByLabel("Password").fill("wrong-password-123");
    await page.getByRole("button", { name: /Sign in/i }).click();
    await expect(page.getByText(/Invalid/i)).toBeVisible({ timeout: 10_000 });

    await loginAsDemoUser(page);

    await page.goto("/account/profile");
    await expect(page.getByRole("heading", { name: "Profile" })).toBeVisible();
    await page.getByRole("button", { name: "dark" }).click();
    await expect(page.locator("html")).toHaveClass(/dark/);
    await page.getByRole("button", { name: "light" }).click();
    await expect(page.locator("html")).not.toHaveClass(/dark/);

    await page.goto("/account/security");
    await expect(page.getByRole("heading", { name: "Security" })).toBeVisible();
    await expect(page.getByText(/Active sessions/i)).toBeVisible();
    await expectNoSeriousA11yViolations(page);
  });
});
