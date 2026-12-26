import { expect, test } from "@playwright/test";

// Run against a live Docker Compose stack (PostgreSQL + Redis + Backend + Nginx).
// Not executed in the local sandbox where Docker/PostgreSQL are unavailable.
test.describe("StoneCrusher ERP smoke flow", () => {
  test("redirects unauthenticated visitors to login page", async ({ page }) => {
    await page.goto("/");
    await expect(page).toHaveURL(/\/login/);
    await expect(page.getByRole("heading", { name: /Sign in to your plant/i })).toBeVisible();
  });

  test("signs in using env credentials and renders live dashboard", async ({ page }) => {
    const email = process.env.E2E_EMAIL;
    const password = process.env.E2E_PASSWORD;
    test.skip(!email || !password, "Set E2E_EMAIL and E2E_PASSWORD to run authenticated smoke test.");

    await page.goto("/login");
    await page.getByLabel(/Email address/i).fill(email!);
    await page.getByLabel(/Password/i).fill(password!);
    await page.getByRole("button", { name: /^Sign in$/i }).click();
    await expect(page.getByRole("heading", { name: /Executive Dashboard/i })).toBeVisible();
  });
});
