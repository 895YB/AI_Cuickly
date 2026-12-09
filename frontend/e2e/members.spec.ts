import { expect, test } from "@playwright/test";
import { newOrganization, signIn, uniqueEmail, watchErrors } from "./helpers.ts";

test("an owner invites a viewer, who joins and gets read-only access", async ({ browser }) => {
  const ownerContext = await browser.newContext();
  const owner = await ownerContext.newPage();
  const ownerErrors = watchErrors(owner);
  const ownerEmail = uniqueEmail("owner");
  await newOrganization(owner, ownerEmail, "E2E Members Co");

  // A new organization lands on Members: invite a viewer and take the one-time link.
  await expect(owner).toHaveURL(/\/app\/settings\/members/);
  const viewerEmail = uniqueEmail("viewer");
  await owner.getByLabel("Email").fill(viewerEmail);
  await owner.getByLabel("Role", { exact: true }).selectOption("viewer");
  await owner.getByRole("button", { name: "Create invitation" }).click();
  const link = await owner.getByLabel("Invitation link").inputValue();
  expect(link).toMatch(/\/invite\/[A-Za-z0-9_-]{20,}$/);

  // The invitee opens the link in their own browser, signs in, and accepts.
  const viewerContext = await browser.newContext();
  const viewer = await viewerContext.newPage();
  const viewerErrors = watchErrors(viewer);
  const invitePath = new URL(link).pathname;
  await viewer.goto(invitePath);
  await expect(viewer).toHaveURL(/\/login/);
  await viewer.getByLabel("Work email").fill(viewerEmail);
  await viewer.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(viewer.getByText("E2E Members Co")).toBeVisible();
  await viewer.getByRole("button", { name: "Accept invitation" }).click();
  await expect(viewer).toHaveURL(/\/app/);

  // Every page in the viewer's own navigation loads without asking the API for anything the
  // role cannot have (the error watcher fails the test on any 403).
  const links = await viewer
    .locator("aside a[href^='/app/']")
    .evaluateAll((as) => [...new Set(as.map((a) => a.getAttribute("href") ?? ""))]);
  expect(links).not.toContain("/app/integrations");
  for (const href of links) {
    await viewer.goto(href);
    await expect(viewer.getByRole("heading", { level: 1 })).toBeVisible();
    await viewer.waitForLoadState("networkidle");
  }

  // Viewers can read but not change: no connecting providers, no inviting people.
  await viewer.goto("/app/integrations");
  await expect(viewer.getByText("Integrations are not visible to your role")).toBeVisible();
  await expect(viewer.getByLabel("Organization name")).toHaveCount(0);
  await viewer.goto("/app/settings/members");
  await expect(viewer.getByText("Members are not visible to your role")).toBeVisible();

  // The link works once.
  const third = await browser.newContext();
  const intruder = await third.newPage();
  await signIn(intruder, uniqueEmail("intruder"), invitePath);
  await expect(intruder.getByRole("button", { name: "Accept invitation" })).toBeDisabled();

  // The owner sees the new member.
  await owner.reload();
  await expect(owner.getByLabel(`Role for ${viewerEmail}`)).toHaveValue("viewer");
  expect([...ownerErrors, ...viewerErrors]).toEqual([]);
  await Promise.all([ownerContext.close(), viewerContext.close(), third.close()]);
});

test("signing out ends the session", async ({ page }) => {
  await newOrganization(page, uniqueEmail("signout"), "E2E Sign Out Co");
  await page.getByRole("button", { name: "Account menu" }).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/(login)?$/);
  const me = await page.request.get("/api/v1/me");
  expect(me.status()).toBe(401);
  await page.goto("/app/overview");
  await expect(page).toHaveURL(/\/login/);
});
