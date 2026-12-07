import { expect, test } from "@playwright/test";
import { expectNoSeriousA11yViolations, loginAsDemoUser } from "./fixtures";

test.describe("E2E-09 Members, Notifications, and Billing", () => {
  test("renders members RBAC list, notifications settings, and billing plans page", async ({
    page,
  }) => {
    const orgSlug = await loginAsDemoUser(page);

    await page.goto(`/o/${orgSlug}/settings/members`);
    await expect(page.getByRole("heading", { name: "Members", exact: true })).toBeVisible();
    await expectNoSeriousA11yViolations(page);

    await page.goto(`/o/${orgSlug}/settings/notifications`);
    await expect(
      page.getByRole("heading", { name: "Notification channels", exact: true })
    ).toBeVisible();

    await page.goto(`/o/${orgSlug}/settings/billing`);
    await expect(page.getByRole("heading", { name: /Billing/i })).toBeVisible();
    await expect(page.getByText("Current subscription")).toBeVisible();
    await expectNoSeriousA11yViolations(page);
  });
});
