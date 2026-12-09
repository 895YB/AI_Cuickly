import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { App } from "../App.tsx";
import { renderWithProviders } from "../test/render.tsx";
import { ME_OWNER, NO_DATA, mockApi } from "../test/mockApi.ts";

beforeEach(() => localStorage.clear());

describe("sign-in and guards", () => {
  it("sends signed-out visitors to the sign-in page", async () => {
    mockApi({
      "GET /api/v1/me": { status: 401, body: { title: "Not authenticated" } },
      "GET /api/v1/auth/config": { status: 200, body: { provider: "dev" } },
    });
    renderWithProviders(<App />, { route: "/app/directory" });
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(await screen.findByText(/Local development sign-in/)).toBeInTheDocument();
  });

  it("dev sign-in posts the email, then opens the app", async () => {
    let signedIn = false;
    const calls = mockApi({
      "GET /api/v1/me": () =>
        signedIn ? { status: 200, body: ME_OWNER } : { status: 401, body: {} },
      "GET /api/v1/auth/config": { status: 200, body: { provider: "dev" } },
      "POST /api/v1/auth/dev-login": () => {
        signedIn = true;
        return { status: 204 };
      },
      "GET /api/v1/overview": { status: 200, body: NO_DATA },
    });
    renderWithProviders(<App />, { route: "/login?return_to=/app" });
    await userEvent.type(await screen.findByLabelText("Work email"), "owner@example.com");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { name: "Overview" })).toBeInTheDocument();
    expect(await screen.findByText("No spend data yet")).toBeInTheDocument();
    const login = calls.find((c) => c.path === "/api/v1/auth/dev-login");
    expect(login?.body).toEqual({ email: "owner@example.com", name: null });
    expect(login?.headers["X-Org-Id"]).toBeUndefined();
  });

  it("shows the WorkOS button when WorkOS is the provider", async () => {
    mockApi({
      "GET /api/v1/me": { status: 401, body: {} },
      "GET /api/v1/auth/config": { status: 200, body: { provider: "workos" } },
    });
    renderWithProviders(<App />, { route: "/login" });
    expect(await screen.findByRole("button", { name: "Continue to sign in" })).toBeInTheDocument();
    expect(screen.queryByLabelText("Work email")).not.toBeInTheDocument();
  });

  it("sends users without an organization to onboarding", async () => {
    mockApi({ "GET /api/v1/me": { status: 200, body: { ...ME_OWNER, memberships: [] } } });
    renderWithProviders(<App />, { route: "/app" });
    expect(
      await screen.findByRole("heading", { name: "Create your organization" }),
    ).toBeInTheDocument();
  });

  it("sends the selected organization in X-Org-Id", async () => {
    const calls = mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/members": { status: 200, body: [] },
      "GET /api/v1/invitations": { status: 200, body: [] },
    });
    renderWithProviders(<App />, { route: "/app/settings/members" });
    await waitFor(() => expect(calls.some((c) => c.path === "/api/v1/members")).toBe(true));
    expect(calls.find((c) => c.path === "/api/v1/members")?.headers["X-Org-Id"]).toBe("org-a");
  });
});
