import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end tests against the running stack (docker compose up): the Vite dev server on
 * :5173 proxies the API, so this is the same origin a browser uses. Each test signs in as a
 * fresh, unique user through the local development sign-in, so tests never share state.
 *
 * Locally, E2E_CHANNEL=chrome uses the installed Chrome instead of downloading a browser.
 */
const CI = Boolean(process.env.CI);

export default defineConfig({
  testDir: "./e2e",
  timeout: 45_000,
  expect: { timeout: 10_000 },
  fullyParallel: true,
  workers: CI ? 2 : 3,
  retries: CI ? 1 : 0,
  forbidOnly: CI,
  reporter: CI ? [["github"], ["html", { open: "never" }]] : [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:5173",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"], channel: process.env.E2E_CHANNEL || undefined },
    },
    {
      name: "mobile",
      testMatch: /smoke\.spec\.ts/,
      use: { ...devices["Pixel 7"], channel: process.env.E2E_CHANNEL || undefined },
    },
  ],
});
