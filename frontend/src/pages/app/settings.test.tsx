import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { App } from "../../App.tsx";
import { ME_OWNER, meWithRole, mockApi } from "../../test/mockApi.ts";
import { renderWithProviders } from "../../test/render.tsx";

const ROLES = [
  { role: "owner", description: "Full control.", permissions: ["org:read", "org:write"] },
  { role: "viewer", description: "Read access.", permissions: ["org:read"] },
];

describe("Organization settings", () => {
  it("lets an owner rename the organization and lists what each role can do", async () => {
    const calls = mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/roles": { status: 200, body: ROLES },
      "PATCH /api/v1/orgs/current": { status: 200, body: { id: "org-a", name: "Acme Labs" } },
    });
    renderWithProviders(<App />, { route: "/app/settings/organization" });
    expect(await screen.findByText("Read access.")).toBeInTheDocument();
    expect(screen.getByText("USD (all amounts, no conversion)")).toBeInTheDocument();

    const name = screen.getByLabelText("Name");
    const save = screen.getByRole("button", { name: "Save" });
    expect(save).toBeDisabled(); // nothing changed yet
    await userEvent.clear(name);
    await userEvent.type(name, "Acme Labs");
    await userEvent.click(save);
    expect(await screen.findByText("Saved.")).toBeInTheDocument();
    const patch = calls.find((c) => c.method === "PATCH");
    expect(patch?.body).toEqual({ name: "Acme Labs" });
  });

  it("lets only an owner delete the organization, after typing its name", async () => {
    const assign = vi.fn();
    const original = window.location;
    Object.defineProperty(window, "location", {
      configurable: true,
      value: { ...original, assign },
    });
    try {
      const calls = mockApi({
        "GET /api/v1/me": { status: 200, body: ME_OWNER },
        "GET /api/v1/roles": { status: 200, body: ROLES },
        "DELETE /api/v1/orgs/current": { status: 204, body: null },
      });
      renderWithProviders(<App />, { route: "/app/settings/organization" });
      const confirm = await screen.findByLabelText("Type Acme to confirm");
      const button = screen.getByRole("button", { name: "Delete organization" });
      await userEvent.type(confirm, "acme");
      expect(button).toBeDisabled();
      await userEvent.clear(confirm);
      await userEvent.type(confirm, "Acme");
      await userEvent.click(button);
      await waitFor(() => expect(assign).toHaveBeenCalledWith("/app"));
      expect(calls.find((c) => c.method === "DELETE")?.body).toEqual({ confirm_name: "Acme" });
    } finally {
      Object.defineProperty(window, "location", { configurable: true, value: original });
    }
  });

  it("shows a viewer the name without a form", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: meWithRole("viewer") },
      "GET /api/v1/roles": { status: 200, body: ROLES },
    });
    renderWithProviders(<App />, { route: "/app/settings/organization" });
    expect(await screen.findByText("Read access.")).toBeInTheDocument();
    expect(screen.queryByLabelText("Name")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Delete organization" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Members" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Audit log" })).not.toBeInTheDocument();
  });
});

describe("Your account", () => {
  it("deletes the account after the email is typed back, and explains a refusal", async () => {
    const assign = vi.fn();
    const original = window.location;
    Object.defineProperty(window, "location", {
      configurable: true,
      value: { ...original, assign },
    });
    try {
      const calls = mockApi({
        "GET /api/v1/me": { status: 200, body: ME_OWNER },
        "DELETE /api/v1/me": {
          status: 409,
          body: { title: "Conflict", status: 409, detail: "You are the only owner of Acme." },
        },
      });
      renderWithProviders(<App />, { route: "/app/settings/account" });
      const confirm = await screen.findByLabelText("Type your email to confirm");
      const button = screen.getByRole("button", { name: "Delete my account" });
      expect(button).toBeDisabled();
      await userEvent.type(confirm, ME_OWNER.email);
      await userEvent.click(button);
      expect(await screen.findByText(/You are the only owner of Acme./)).toBeInTheDocument();
      expect(assign).not.toHaveBeenCalled();
      expect(calls.filter((c) => c.method === "DELETE")).toHaveLength(1);
    } finally {
      Object.defineProperty(window, "location", { configurable: true, value: original });
    }
  });
});

const INVITE = {
  org_name: "Globex",
  email: "owner@example.com",
  role: "viewer",
  status: "pending",
};

describe("Accepting an invitation", () => {
  it("joins the organization and opens the app", async () => {
    const calls = mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "POST /api/v1/invitations/lookup": { status: 200, body: INVITE },
      "POST /api/v1/invitations/accept": { status: 200, body: { id: "org-a" } },
      "GET /api/v1/overview": { status: 200, body: null },
    });
    renderWithProviders(<App />, { route: "/invite/tok-123" });
    expect(await screen.findByText("Globex")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Accept invitation" }));
    await waitFor(() =>
      expect(calls.some((c) => c.path === "/api/v1/invitations/accept")).toBe(true),
    );
    const accept = calls.find((c) => c.path === "/api/v1/invitations/accept");
    expect(accept?.body).toEqual({ token: "tok-123" });
    expect(accept?.headers["X-Org-Id"]).toBeUndefined(); // not scoped to an organization
  });

  it("will not accept for a different account", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "POST /api/v1/invitations/lookup": {
        status: 200,
        body: { ...INVITE, email: "someone.else@example.com" },
      },
    });
    renderWithProviders(<App />, { route: "/invite/tok-123" });
    expect(await screen.findByRole("alert")).toHaveTextContent("signed in as owner@example.com");
    expect(screen.getByRole("button", { name: "Accept invitation" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Sign out" })).toBeInTheDocument();
  });

  it("explains an invitation that was already used", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "POST /api/v1/invitations/lookup": { status: 200, body: { ...INVITE, status: "accepted" } },
    });
    renderWithProviders(<App />, { route: "/invite/tok-123" });
    expect(await screen.findByText("This invitation is accepted.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Accept invitation" })).toBeDisabled();
  });
});
