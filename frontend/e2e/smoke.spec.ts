import { expect, test } from "@playwright/test";
import { watchErrors } from "./helpers.ts";

test("homepage renders, claims only what is true, and shows no INR", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
  const html = await page.content();
  expect(html).not.toMatch(/₹|\bINR\b|lakh|crore/i);
  // Only connectors tested against a real account are called available.
  await expect(page.locator("li", { hasText: "OpenAI" }).getByText("Available")).toBeVisible();
  await expect(page.locator("li", { hasText: "Cursor" }).getByText("Beta")).toBeVisible();
  expect(errors).toEqual([]);
});

test("the app sends signed-out visitors to sign in", async ({ page }) => {
  await page.goto("/app/cost");
  await expect(page).toHaveURL(/\/login/);
  await expect(page.getByLabel("Work email")).toBeVisible();
});
