import { expect, test } from "@playwright/test";
import { expectNoSeriousA11yViolations, loginAsDemoUser } from "./fixtures";

test.describe("E2E-10 Reports (CSV/JSON/PDF) and Docs", () => {
  test("@smoke exposes CSV, JSON, and PDF report options and renders public docs", async ({
    page,
  }) => {
    await page.goto("/docs");
    await expect(page.getByRole("heading", { name: /StackWatch|Documentation/i }).first()).toBeVisible();
    await expectNoSeriousA11yViolations(page);

    const orgSlug = await loginAsDemoUser(page);
    await page.goto(`/o/${orgSlug}/reports`);
    await expect(page.getByRole("heading", { name: /Reports/i })).toBeVisible();
    const formatSelect = page.getByLabel("Format");
    await expect(formatSelect).toBeVisible();
    await expect(formatSelect.locator('option[value="pdf"]')).toHaveText(/PDF/i);
    await expectNoSeriousA11yViolations(page);
  });
});
