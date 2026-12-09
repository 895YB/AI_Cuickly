import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { App } from "../../App.tsx";
import type { Adoption, Integration } from "../../lib/api.ts";
import { ME_OWNER, NO_DATA, meWithRole, mockApi } from "../../test/mockApi.ts";
import { renderWithProviders } from "../../test/render.tsx";

const DAYS = Array.from({ length: 7 }, (_, i) => ({
  date: `2026-12-0${i + 3}`,
  active_users: i === 6 ? 0 : 3,
}));

const MEASURED: Adoption = {
  evidence: "measured",
  start: "2026-12-03",
  end: "2026-12-09",
  previous_start: "2026-11-26",
  previous_end: "2026-12-02",
  idle_days: 30,
  seats: { total: 10, used_in_range: 4, idle: 3, new_unused: 1, pending_cancellation: 1 },
  active_users: { current: 4, previous: 2 },
  daily: DAYS,
  by_department: [
    { department: "Engineering", seats: 6, used: 4, idle: 1 },
    { department: "Not in the directory", seats: 4, used: 0, idle: 2 },
  ],
  features: [{ name: "Code completion", users: 4, activity: 310 }],
  editors: [{ name: "vscode", users: 4, activity: 310 }],
  models: [{ name: "gpt-5.4", users: 2, activity: 40 }],
  api_models: [],
  idle_seats: [
    {
      seat_id: "s1",
      tool: "GitHub Copilot",
      login: "bob",
      person: null,
      department: null,
      plan_type: "business",
      assigned_at: "2026-05-01T00:00:00Z",
      last_used_on: "2026-10-25",
      last_activity_editor: "vscode/1.106.0/copilot/1.388.0",
      days_idle: 45,
      pending_cancellation_date: "2026-12-31",
    },
  ],
  logins: [
    {
      external_user_id: "2",
      login: "bob",
      person_id: null,
      person: null,
      link_id: null,
      last_used_on: "2026-10-25",
    },
  ],
  tools: [
    {
      tool: "GitHub Copilot",
      name: "GitHub",
      health: "healthy",
      last_synced_at: "2026-12-09T08:00:00Z",
    },
  ],
};

const NONE: Adoption = {
  ...MEASURED,
  evidence: "none",
  seats: null,
  active_users: null,
  daily: [],
  by_department: [],
  features: [],
  editors: [],
  models: [],
  idle_seats: null,
  logins: null,
  tools: [],
};

describe("Adoption", () => {
  it("shows measured seats, active users, departments and idle-seat evidence", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/adoption": { status: 200, body: MEASURED },
      "GET /api/v1/people": { status: 200, body: [] },
    });
    renderWithProviders(<App />, { route: "/app/adoption" });
    expect(await screen.findByText("Active users")).toBeInTheDocument();
    expect(screen.getByText("+2")).toBeInTheDocument();
    expect(screen.getByText("40%")).toBeInTheDocument(); // 4 of 10 seats used
    expect(screen.getByText(/4 of 10 seats/)).toBeInTheDocument();
    expect(screen.getByText("Idle seats (30+ days)")).toBeInTheDocument();
    expect(screen.getByText("1 pending cancellation")).toBeInTheDocument();
    expect(screen.queryByText("DEMO")).not.toBeInTheDocument();
    const idle = screen
      .getByRole("heading", { name: "Idle seats (1)" })
      .closest("section") as HTMLElement;
    expect(within(idle).getByText("45")).toBeInTheDocument();
    expect(within(idle).getByText(/Last activity in vscode/)).toBeInTheDocument();
    expect(within(idle).getByText(/Ends Dec 31, 2026/)).toBeInTheDocument();
    expect(screen.getByText("Match GitHub logins to people")).toBeInTheDocument();
  });

  it("links an unmatched login to a person", async () => {
    const calls = mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/adoption": { status: 200, body: MEASURED },
      "GET /api/v1/people": {
        status: 200,
        body: [{ id: "p1", email: "bob@co.example", full_name: "Bob B" }],
      },
      "POST /api/v1/identity-links": { status: 201, body: { id: "l1" } },
    });
    renderWithProviders(<App />, { route: "/app/adoption" });
    const select = await screen.findByLabelText("Person for bob");
    await screen.findByRole("option", { name: "Bob B" });
    await userEvent.selectOptions(select, "p1");
    await userEvent.click(screen.getByRole("button", { name: "Link" }));
    const post = calls.find((c) => c.method === "POST");
    expect(post?.body).toEqual({ external_user_id: "2", person_id: "p1" });
  });

  it("gives viewers aggregates without per-person lists or linking", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: meWithRole("viewer") },
      "GET /api/v1/adoption": {
        status: 200,
        body: { ...MEASURED, idle_seats: null, logins: null },
      },
    });
    renderWithProviders(<App />, { route: "/app/adoption" });
    expect(await screen.findByText("Active users")).toBeInTheDocument();
    expect(screen.queryByText("bob")).not.toBeInTheDocument();
    expect(screen.queryByText("Match GitHub logins to people")).not.toBeInTheDocument();
  });

  it("labels demo data and invents nothing for a real org without seats", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/adoption": { status: 200, body: { ...MEASURED, evidence: "demo", logins: [] } },
    });
    const { unmount } = renderWithProviders(<App />, { route: "/app/adoption" });
    expect(await screen.findAllByText("DEMO")).not.toHaveLength(0);
    unmount();
    mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/adoption": { status: 200, body: NONE },
    });
    renderWithProviders(<App />, { route: "/app/adoption" });
    expect(await screen.findByText("No AI tool seats connected yet")).toBeInTheDocument();
    expect(screen.queryByText("Active users")).not.toBeInTheDocument();
  });
});

describe("Copilot on other pages", () => {
  it("connects GitHub Copilot with an organization and a token", async () => {
    const calls = mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/integrations": { status: 200, body: [] },
      "POST /api/v1/integrations": { status: 400, body: { detail: "nope" } },
    });
    renderWithProviders(<App />, { route: "/app/integrations" });
    await userEvent.selectOptions(await screen.findByLabelText("Provider"), "github_copilot");
    const submit = screen.getByRole("button", { name: /Check token and connect/ });
    await userEvent.type(screen.getByLabelText("GitHub personal access token"), "ghp_abc12345xyz");
    expect(submit).toBeDisabled(); // the organization is required
    await userEvent.type(screen.getByLabelText("GitHub organization"), "acme");
    await userEvent.click(submit);
    await screen.findByRole("alert");
    const post = calls.find((c) => c.method === "POST");
    expect(post?.body).toMatchObject({
      provider: "github_copilot",
      account: "acme",
      name: "GitHub Copilot",
    });
  });

  it("shows seats instead of spend for a Copilot integration", async () => {
    const copilot: Integration = {
      id: "int-2",
      provider: "github_copilot",
      provider_name: "GitHub Copilot",
      provider_status: "beta",
      config: {},
      name: "GitHub",
      status: "active",
      health: "healthy",
      credential_hint: "wxyz",
      sync_from: "2026-09-10",
      data_through: "2026-12-08",
      last_attempt_at: "2026-12-09T08:00:00Z",
      last_success_at: "2026-12-09T08:00:00Z",
      last_error: null,
      provider_refreshed_at: null,
      created_at: "2026-12-01T00:00:00Z",
      account: "acme",
      seats: 12,
      reconciliation: null,
      spend_30d: "0.00",
      held_out_rows: 0,
    };
    mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/integrations": { status: 200, body: [copilot] },
      "GET /api/v1/external-entities": { status: 200, body: [] },
      "GET /api/v1/attribution-rules": { status: 200, body: [] },
      "GET /api/v1/projects": { status: 200, body: [] },
    });
    renderWithProviders(<App />, { route: "/app/integrations" });
    expect(await screen.findByText("Assigned seats")).toBeInTheDocument();
    expect(screen.getByText("12")).toBeInTheDocument();
    expect(screen.getByText("acme")).toBeInTheDocument();
    expect(screen.queryByText("Spend, last 30 days")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Replace token" })).toBeInTheDocument();
  });

  it("says 'no spend' instead of 'syncing' when synced providers report nothing", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/overview": {
        status: 200,
        body: {
          ...NO_DATA,
          integrations: [
            {
              provider: "GitHub Copilot · GitHub",
              status: "healthy",
              last_synced_at: "2026-12-09T08:00:00Z",
            },
          ],
        },
      },
      "GET /api/v1/integrations": { status: 200, body: [] },
    });
    renderWithProviders(<App />, { route: "/app" });
    expect(await screen.findByText("No usage-based spend to show")).toBeInTheDocument();
    expect(screen.queryByText("The first sync is running")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "See Copilot adoption" })).toHaveAttribute(
      "href",
      "/app/adoption",
    );
  });
});
