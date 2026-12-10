import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { newOrganization, uniqueEmail, watchErrors } from "./helpers.ts";

test("a budget is created, edited and deleted", async ({ page }) => {
  const errors = watchErrors(page);
  await newOrganization(page, uniqueEmail("budget"), "Budget Co");
  await page.goto("/app/control");
  await page.getByRole("button", { name: "New budget" }).click();
  await page.getByLabel("Name").fill("All AI spend");
  await page.getByLabel("Amount (USD)").fill("5000.00");
  await page.getByRole("button", { name: "Create budget" }).click();

  const row = page.getByRole("listitem").filter({ hasText: "All AI spend" });
  await expect(row).toContainText("of $5,000.00");
  await row.getByRole("button", { name: "Edit" }).click();
  await page.getByLabel("Amount (USD)").fill("7500.00");
  await page.getByRole("button", { name: "Save budget" }).click();
  await expect(row).toContainText("of $7,500.00");

  page.once("dialog", (d) => void d.accept());
  await row.getByRole("button", { name: "Delete" }).click();
  await expect(page.getByText("No budgets yet")).toBeVisible();
  expect(errors).toEqual([]);
});

test("Cost exports the spend as a USD CSV", async ({ page }) => {
  const errors = watchErrors(page);
  await newOrganization(page, uniqueEmail("export"), "Export Co");
  await page.goto("/app/overview");
  await page.getByRole("button", { name: "Explore the demo workspace" }).click();
  await expect(page.getByText("DEMO DATA", { exact: true })).toBeVisible();
  await page.goto("/app/cost");
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Export CSV" }).click(),
  ]);
  expect(download.suggestedFilename()).toMatch(
    /^cairn-spend-\d{4}-\d{2}-\d{2}-\d{4}-\d{2}-\d{2}\.csv$/,
  );
  const csv = await readFile((await download.path()) as string, "utf-8");
  const [header, ...rows] = csv.trim().split(/\r?\n/);
  expect(header).toMatch(/^date,provider,cost_usd,/);
  expect(rows.length).toBeGreaterThan(10);
  expect(rows.every((r) => r.endsWith(",demo"))).toBe(true);
  expect(csv).not.toMatch(/₹|INR|€|£/);
  expect(errors).toEqual([]);
});

test("an owner deletes the organization and is offered a new one", async ({ page }) => {
  const errors = watchErrors(page);
  await newOrganization(page, uniqueEmail("delete"), "Short Lived Co");
  await page.goto("/app/settings/organization");
  const button = page.getByRole("button", { name: "Delete organization" });
  await page.getByLabel("Type Short Lived Co to confirm").fill("Short Lived");
  await expect(button).toBeDisabled();
  await page.getByLabel("Type Short Lived Co to confirm").fill("Short Lived Co");
  await button.click();
  // With no organization left, the app asks for a new one.
  await expect(page.getByLabel("Organization name")).toBeVisible();
  expect(errors).toEqual([]);
});
