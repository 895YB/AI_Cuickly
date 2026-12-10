import { expect, test } from "@playwright/test";
import { newOrganization, uniqueEmail, watchErrors } from "./helpers.ts";

// [path, heading, must show data]. Pages marked true fail on any empty state in the demo:
// a visitor exploring the demo should never meet "No ... yet" on a page about spend.
const PAGES: [string, RegExp, boolean][] = [
  ["/app/overview", /Overview/, true],
  ["/app/graph", /Asset Graph/, true],
  ["/app/visibility", /Visibility/, true],
  ["/app/adoption", /Adoption/, true],
  ["/app/cost", /Cost/, true],
  ["/app/roi", /ROI/, true],
  ["/app/control", /Control/, false], // budgets are the visitor's own (none yet)
  ["/app/optimization", /Optimization/, true],
  ["/app/integrations", /Integrations/, true],
  ["/app/settings/directory", /Directory/, false], // the directory is the visitor's own
  ["/app/settings/members", /Members/, false],
];

test("every workspace page renders the demo data, labelled, in USD", async ({ page }) => {
  const errors = watchErrors(page);
  await newOrganization(page, uniqueEmail("demo"), "E2E Demo Viewer Co");
  await page.goto("/app/overview");
  await page.getByRole("button", { name: "Explore the demo workspace" }).click();
  await expect(page.getByText("DEMO DATA", { exact: true })).toBeVisible();
  for (const [path, title, hasData] of PAGES) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
    await expect(page.getByText("DEMO DATA", { exact: true })).toBeVisible();
    if (hasData) {
      await page.waitForLoadState("networkidle");
      await expect(page.locator("main [data-empty]"), path).toHaveCount(0);
    }
    const text = await page.locator("main").innerText();
    expect(text, path).not.toMatch(/₹|\bINR\b/);
  }
  // The Asset Graph draws the demo flow, ending in Cairn projects; Visibility lists keys.
  await page.goto("/app/graph");
  await expect(page.getByText("Unattributed").first()).toBeVisible();
  await page.goto("/app/visibility");
  await expect(page.getByRole("cell", { name: /shared-dev/ }).first()).toBeVisible();
  // Integrations lists the demo connections, read-only (nothing can be synced or removed).
  await page.goto("/app/integrations");
  await expect(page.getByText("OpenAI (demo)", { exact: true })).toBeVisible();
  await expect(page.getByText("GitHub Copilot (demo)", { exact: true })).toBeVisible();
  await expect(page.getByRole("cell", { name: /shared-dev/ }).first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Disconnect" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Sync now" })).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("the directory: department, team and person", async ({ page }) => {
  const errors = watchErrors(page);
  await newOrganization(page, uniqueEmail("dir"), "E2E Directory Co");
  await page.goto("/app/settings/directory?tab=departments");
  await page.getByLabel("New department").fill("Engineering");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByRole("cell", { name: "Engineering" })).toBeVisible();

  await page.getByRole("tab", { name: /Teams/ }).click();
  await page.getByLabel("New team").fill("Platform");
  await page.getByLabel("Department").selectOption({ label: "Engineering" });
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByRole("cell", { name: "Platform" })).toBeVisible();

  await page.getByRole("tab", { name: /People/ }).click();
  await page.getByLabel("Email").fill("ana@e2e.example");
  await page.getByLabel("Full name").fill("Ana Lima");
  await page.getByLabel("Team").selectOption({ label: "Platform" });
  await page.getByRole("button", { name: "Add person" }).click();
  await expect(page.getByText("ana@e2e.example")).toBeVisible();
  expect(errors).toEqual([]);
});
