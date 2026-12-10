import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { watchErrors } from "./helpers.ts";

/**
 * The public demo (APP_ENV=demo, AUTH_PROVIDER=guest). Runs only against a demo deployment:
 *   KEEP=1 infra/smoke/demo-smoke.sh
 *   E2E_DEMO=1 E2E_BASE_URL=https://localhost npx playwright test e2e/demo.spec.ts --project=chromium
 * The other specs sign in with the development login, which the demo refuses.
 */
test.skip(!process.env.E2E_DEMO, "needs a demo deployment (E2E_DEMO=1)");
test.use({ ignoreHTTPSErrors: true }); // the rehearsal uses Caddy's local certificate authority

test("a visitor explores the demo without signing up", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/login");
  await expect(page.getByRole("heading", { name: "Live demo" })).toBeVisible();
  await expect(page.getByLabel("Work email")).toHaveCount(0);
  await page.getByRole("button", { name: "Explore the live demo" }).click();

  // Overview: labelled sample data in US dollars.
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await expect(page.getByText("DEMO DATA", { exact: true })).toBeVisible();
  await expect(page.getByText(/\$\d/).first()).toBeVisible();
  await expect(page.getByText(/₹|INR|€|£/)).toHaveCount(0);

  // A direct link and a reload keep the session (cookie on the site's own origin).
  await page.goto("/app/adoption");
  await page.reload();
  await expect(page.getByRole("heading", { name: "Adoption" })).toBeVisible();

  // Budgets: the demo's own are read-only; the guest's own can be created, edited, deleted.
  await page.goto("/app/control");
  await page.getByRole("button", { name: "New budget" }).click();
  await page.getByLabel("Name").fill("My test budget");
  await page.getByLabel("Amount (USD)").fill("5000.00");
  await page.getByRole("button", { name: "Create budget" }).click();
  const row = page.getByRole("listitem").filter({ hasText: "My test budget" });
  await expect(row).toContainText("of $5,000.00");
  await row.getByRole("button", { name: "Edit" }).click();
  await page.getByLabel("Amount (USD)").fill("7500.00");
  await page.getByRole("button", { name: "Save budget" }).click();
  await expect(row).toContainText("of $7,500.00");
  page.once("dialog", (d) => void d.accept());
  await row.getByRole("button", { name: "Delete" }).click();
  await expect(row).toHaveCount(0);

  // Export: USD, every row marked demo.
  await page.goto("/app/cost");
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Export CSV" }).click(),
  ]);
  const csv = await readFile((await download.path()) as string, "utf-8");
  const [header, ...rows] = csv.trim().split(/\r?\n/);
  expect(header).toMatch(/^date,provider,cost_usd,/);
  expect(rows.length).toBeGreaterThan(10);
  expect(rows.every((r) => r.endsWith(",demo"))).toBe(true);
  expect(csv).not.toMatch(/₹|INR|€|£/);

  // Real providers cannot be connected from the demo.
  await page.goto("/app/integrations");
  await expect(page.getByText("DEMO DATA", { exact: true }).first()).toBeVisible();
  expect(errors).toEqual([]);
});

test("visitors cannot see each other's workspaces", async ({ browser }) => {
  const first = await browser.newContext({ ignoreHTTPSErrors: true });
  const second = await browser.newContext({ ignoreHTTPSErrors: true });
  const a = await first.newPage();
  const b = await second.newPage();
  for (const page of [a, b]) {
    await page.goto("/login");
    await page.getByRole("button", { name: "Explore the live demo" }).click();
    await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  }
  const orgA = await a.evaluate(() => localStorage.getItem("cairn.orgId"));
  expect(orgA).toBeTruthy();
  const stolen = await b.evaluate(async (org) => {
    const r = await fetch("/api/v1/budgets", { headers: { "X-Org-Id": org as string } });
    return r.status;
  }, orgA);
  expect(stolen).toBe(403);
  await first.close();
  await second.close();
});
