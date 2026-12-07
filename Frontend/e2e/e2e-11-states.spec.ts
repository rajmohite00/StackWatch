import { expect, test } from "@playwright/test";
import { loginAsDemoUser } from "./fixtures";

test.describe("E2E-11 Loading and Error States", () => {
  test("@smoke displays ErrorState with retry on API 500 and recovers when cleared", async ({
    page,
  }) => {
    const orgSlug = await loginAsDemoUser(page);
    let shouldFail = true;

    await page.route("**/api/v1/organizations/*/overview", async (route) => {
      if (shouldFail) {
        await route.fulfill({
          status: 500,
          contentType: "application/json",
          body: JSON.stringify({
            error: {
              code: "internal_error",
              message: "Simulated upstream outage",
              request_id: "req_e2e_500",
            },
          }),
        });
        return;
      }
      await route.continue();
    });

    await page.goto(`/o/${orgSlug}`);
    await expect(page.getByText(/Simulated upstream outage/i)).toBeVisible({ timeout: 10_000 });
    shouldFail = false;
    await page.getByRole("button", { name: /Try again/i }).click();
    await expect(page.getByText("Projects operational")).toBeVisible({ timeout: 15_000 });
  });
});
