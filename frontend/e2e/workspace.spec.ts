import { expect, test } from "@playwright/test";
import { newOrganization, uniqueEmail, watchErrors } from "./helpers.ts";

const PAGES: [string, RegExp][] = [
  ["/app/overview", /Overview/],
  ["/app/graph", /Asset Graph/],
  ["/app/visibility", /Visibility/],
  ["/app/adoption", /Adoption/],
  ["/app/cost", /Cost/],
  ["/app/roi", /ROI/],
  ["/app/control", /Control/],
  ["/app/optimization", /Optimization/],
  ["/app/integrations", /Integrations/],
  ["/app/settings/directory", /Directory/],
  ["/app/settings/members", /Members/],
];

test("every workspace page renders the demo data, labelled, in USD", async ({ page }) => {
  const errors = watchErrors(page);
  await newOrganization(page, uniqueEmail("demo"), "E2E Demo Viewer Co");
  await page.goto("/app/overview");
  await page.getByRole("button", { name: "Explore the demo workspace" }).click();
  await expect(page.getByText("DEMO DATA", { exact: true })).toBeVisible();
  for (const [path, title] of PAGES) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
    await expect(page.getByText("DEMO DATA", { exact: true })).toBeVisible();
    const text = await page.locator("main").innerText();
    expect(text, path).not.toMatch(/₹|\bINR\b/);
  }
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
