import { expect, type Page } from "@playwright/test";

let counter = 0;

/** A unique email per call, so parallel tests and repeated runs never collide. */
export function uniqueEmail(prefix: string): string {
  counter += 1;
  return `${prefix}-${Date.now().toString(36)}-${process.pid}-${counter}@e2e.example`;
}

/**
 * Collects console errors and failed requests. 401s on /api/v1/me before signing in are the
 * app checking for a session, so they are expected.
 */
export function watchErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => {
    if (m.type() !== "error") return;
    const text = m.text();
    // Resource failures are reported with their URL by the response handler below.
    if (text.startsWith("Failed to load resource")) return;
    errors.push(`console: ${text}`);
  });
  page.on("response", (r) => {
    const status = r.status();
    // 5xx is always a bug; 403 means the UI asked for something the role cannot have.
    if (status >= 500 || status === 403)
      errors.push(`HTTP ${status} ${r.request().method()} ${new URL(r.url()).pathname}`);
  });
  return errors;
}

export async function signIn(page: Page, email: string, path = "/login"): Promise<void> {
  await page.goto(path);
  await page.getByLabel("Work email").fill(email);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
}

/** Signs a new user in and creates their organization; ends on the app. */
export async function newOrganization(page: Page, email: string, org: string): Promise<void> {
  await signIn(page, email);
  await page.getByLabel("Organization name").fill(org);
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page).toHaveURL(/\/app\//);
}
