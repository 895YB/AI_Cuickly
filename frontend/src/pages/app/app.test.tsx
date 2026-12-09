import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { App } from "../../App.tsx";
import { can } from "../../lib/permissions.ts";
import { ME_OWNER, meWithRole, mockApi } from "../../test/mockApi.ts";
import { renderWithProviders } from "../../test/render.tsx";

beforeEach(() => localStorage.clear());

const MEMBERS = [
  {
    id: "m1",
    user_id: "u1",
    email: "owner@example.com",
    name: "Olive Owner",
    role: "owner",
    created_at: "2026-12-01T00:00:00Z",
  },
  {
    id: "m2",
    user_id: "u2",
    email: "fin@example.com",
    name: null,
    role: "finance",
    created_at: "2026-12-02T00:00:00Z",
  },
];

describe("Members", () => {
  it("owners can invite and get a shareable link", async () => {
    const calls = mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/members": { status: 200, body: MEMBERS },
      "GET /api/v1/invitations": { status: 200, body: [] },
      "POST /api/v1/invitations": {
        status: 201,
        body: { accept_url: "http://localhost:5173/invite/tok" },
      },
    });
    renderWithProviders(<App />, { route: "/app/settings/members" });
    await userEvent.type(await screen.findByLabelText("Email"), "new@example.com");
    await userEvent.selectOptions(screen.getByLabelText("Role"), "finance");
    await userEvent.click(screen.getByRole("button", { name: "Create invitation" }));
    expect(await screen.findByLabelText("Invitation link")).toHaveValue(
      "http://localhost:5173/invite/tok",
    );
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      email: "new@example.com",
      role: "finance",
    });
  });

  it("finance members see the list but no management controls", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: meWithRole("finance") },
      "GET /api/v1/members": { status: 200, body: MEMBERS },
      "GET /api/v1/invitations": { status: 200, body: [] },
    });
    renderWithProviders(<App />, { route: "/app/settings/members" });
    const table = await screen.findByRole("table");
    expect(within(table).getByText("fin@example.com")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Create invitation" })).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/Role for/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Remove" })).not.toBeInTheDocument();
  });

  it("shows server errors in plain language", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/members": {
        status: 403,
        body: { title: "Forbidden", detail: "Your role does not allow this (members:read)." },
      },
      "GET /api/v1/invitations": { status: 200, body: [] },
    });
    renderWithProviders(<App />, { route: "/app/settings/members" });
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Your role does not allow this (members:read).",
    );
  });
});

describe("Directory", () => {
  it("previews a CSV import before applying it", async () => {
    const preview = {
      applied: false,
      summary: {
        rows: 2,
        create: 2,
        update: 0,
        unchanged: 0,
        departments_to_create: ["Engineering"],
        teams_to_create: [],
      },
      errors: [],
      warnings: [],
    };
    const calls = mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/people": { status: 200, body: [] },
      "GET /api/v1/teams": { status: 200, body: [] },
      "POST /api/v1/people/import": { status: 200, body: preview },
    });
    renderWithProviders(<App />, { route: "/app/settings/directory" });
    const file = new File(["email\na@x.com\nb@x.com\n"], "org.csv", { type: "text/csv" });
    await userEvent.upload(await screen.findByLabelText("CSV file"), file);
    await userEvent.click(screen.getByRole("button", { name: "Preview" }));
    expect(await screen.findByText(/Preview: 2 rows — 2 new/)).toBeInTheDocument();
    expect(screen.getByText(/New departments: Engineering/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Apply import" })).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST")?.path).toBe("/api/v1/people/import?apply=false");
  });

  it("viewers get read-only tables", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: meWithRole("viewer") },
      "GET /api/v1/people": { status: 200, body: [] },
      "GET /api/v1/teams": { status: 200, body: [] },
    });
    renderWithProviders(<App />, { route: "/app/settings/directory" });
    expect(await screen.findByText("No people yet.")).toBeInTheDocument();
    expect(screen.queryByLabelText("CSV file")).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Audit log" })).not.toBeInTheDocument();
  });
});

describe("permissions mirror", () => {
  it("matches the server role map", () => {
    expect(can("owner", "members:write")).toBe(true);
    expect(can("finance", "audit:read")).toBe(true);
    expect(can("finance", "directory:write")).toBe(false);
    expect(can("team_lead", "members:read")).toBe(true);
    expect(can("viewer", "members:read")).toBe(false);
    expect(can(undefined, "members:read")).toBe(false);
  });
});
