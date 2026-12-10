import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { App } from "../../App.tsx";
import type { AiApp, AlertRuleItem, AppRegistry, ControlAccess } from "../../lib/api.ts";
import { ME_OWNER, meWithRole, mockApi } from "../../test/mockApi.ts";
import { renderWithProviders } from "../../test/render.tsx";

const REGISTRY: AppRegistry = {
  evidence: "measured",
  currency: "USD",
  start: "2026-12-03",
  end: "2026-12-09",
  apps: [
    {
      id: "a1",
      name: "OpenAI API",
      vendor: "OpenAI",
      category: "model_api",
      status: "not_approved",
      owner_team_id: null,
      owner_team: null,
      url: null,
      notes: null,
      review_by: null,
      review_overdue: false,
      decision_note: "Use the approved gateway",
      decided_by: "owner@example.com",
      decided_at: "2026-12-08T10:00:00Z",
      sources: [{ kind: "integration", ref: "i1", label: "OpenAI · main", spend: "120.00" }],
      spend: "120.00",
    },
  ],
  unregistered: [
    { kind: "subscription", ref: "s1", label: "Subscription: Chat tool", spend: "40.00" },
  ],
  counts: { approved: 0, under_review: 0, not_approved: 1, retired: 0, unregistered: 1 },
};

const RULES: AlertRuleItem[] = [
  {
    kind: "budget_threshold",
    label: "Budget threshold crossed",
    description: "Spend reaches a threshold.",
    enabled: true,
    email: true,
    roles: ["owner", "admin", "finance"],
    allowed_roles: ["owner", "admin", "finance", "team_lead"],
    customized: false,
  },
  {
    kind: "anomaly",
    label: "Unusual daily spend",
    description: "A spike or drop.",
    enabled: true,
    email: true,
    roles: ["owner"],
    allowed_roles: ["owner", "admin", "finance"],
    customized: true,
  },
];

const ACCESS: ControlAccess = {
  roles: [
    { role: "owner", description: "", permissions: ["apps:write", "org:read", "spend:write"] },
    { role: "finance", description: "", permissions: ["org:read", "spend:write"] },
    { role: "team_lead", description: "", permissions: ["org:read"] },
  ],
  team_leads: [{ user_id: "u9", email: "lead@example.com", name: "Lee Lead", teams: [] }],
  teams: [
    { id: "t1", name: "Alpha" },
    { id: "t2", name: "Beta" },
  ],
};

function routes(role = "owner") {
  return {
    "GET /api/v1/me": { status: 200, body: role === "owner" ? ME_OWNER : meWithRole(role) },
    "GET /api/v1/budgets": { status: 200, body: [] },
    "GET /api/v1/spend/breakdown": {
      status: 200,
      body: { evidence: "measured", currency: "USD", rows: [], total: "0.00" },
    },
    "GET /api/v1/applications": { status: 200, body: REGISTRY },
    "GET /api/v1/alert-rules": { status: 200, body: RULES },
    "GET /api/v1/control/access": { status: 200, body: ACCESS },
    "GET /api/v1/teams": { status: 200, body: [] },
    "GET /api/v1/departments": { status: 200, body: [] },
    "GET /api/v1/projects": { status: 200, body: [] },
  };
}

describe("Control", () => {
  it("opens budgets from the old Cost link", async () => {
    mockApi(routes());
    renderWithProviders(<App />, { route: "/app/cost?tab=budgets" });
    expect(await screen.findByRole("heading", { name: "Control" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Budgets" })).toHaveAttribute("aria-selected", "true");
  });

  it("lists the registry and adds an app from data not in the registry", async () => {
    const calls = mockApi({
      ...routes(),
      "POST /api/v1/applications": { status: 201, body: REGISTRY.apps[0] },
    });
    renderWithProviders(<App />, { route: "/app/control?tab=apps" });
    expect(await screen.findByText("Use the approved gateway")).toBeInTheDocument();
    expect(screen.getAllByText("Not approved").length).toBeGreaterThan(0);
    await userEvent.click(screen.getByRole("button", { name: "Add to registry" }));
    expect(screen.getByLabelText("Name")).toHaveValue("Chat tool");
    expect(screen.getByRole("checkbox", { name: "Subscription: Chat tool" })).toBeChecked();
    await userEvent.click(screen.getByRole("button", { name: "Add app" }));
    const post = calls.find((c) => c.method === "POST");
    expect(post?.body).toMatchObject({
      name: "Chat tool",
      status: "under_review",
      sources: [{ kind: "subscription", ref: "s1" }],
    });
  });

  it("hides registry changes from finance", async () => {
    mockApi(routes("finance"));
    renderWithProviders(<App />, { route: "/app/control?tab=apps" });
    expect(await screen.findByText("OpenAI API")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add to registry" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
  });

  it("saves an alert rule with the chosen roles", async () => {
    const calls = mockApi({
      ...routes(),
      "PUT /api/v1/alert-rules/budget_threshold": { status: 200, body: RULES[0] },
    });
    renderWithProviders(<App />, { route: "/app/control?tab=rules" });
    const row = (await screen.findByText("Budget threshold crossed")).closest("li") as HTMLElement;
    await userEvent.click(within(row).getByLabelText("Finance"));
    await userEvent.click(within(row).getByLabelText("Team leads (their teams' budgets only)"));
    await userEvent.click(within(row).getByRole("button", { name: /Save/ }));
    const put = calls.find((c) => c.method === "PUT");
    expect(put?.body).toEqual({
      enabled: true,
      email: true,
      roles: ["owner", "admin", "team_lead"],
    });
    const anomaly = screen.getByText("Unusual daily spend").closest("li") as HTMLElement;
    expect(within(anomaly).queryByText(/Team leads/)).not.toBeInTheDocument();
  });

  it("assigns teams to a team lead", async () => {
    const calls = mockApi({
      ...routes(),
      "PUT /api/v1/control/team-scopes/u9": { status: 200, body: ACCESS.team_leads[0] },
    });
    renderWithProviders(<App />, { route: "/app/control?tab=access" });
    expect(
      await screen.findByText(/No teams yet, so this team lead sees no spend/),
    ).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Alpha"));
    await userEvent.click(screen.getByRole("button", { name: "Save teams" }));
    expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ team_ids: ["t1"] });
  });

  it("shows demo apps and team leads read-only beside editable ones", async () => {
    const demoApp = { ...(REGISTRY.apps[0] as AiApp), id: "d1", name: "Anthropic API", demo: true };
    const demoLead = {
      user_id: "d9",
      email: "support-lead@demo.example",
      name: "Support Tools lead",
      teams: [{ id: "dt", name: "Support Tools" }],
      demo: true,
    };
    mockApi({
      ...routes(),
      "GET /api/v1/applications": {
        status: 200,
        body: { ...REGISTRY, apps: [demoApp, ...REGISTRY.apps] },
      },
      "GET /api/v1/control/access": {
        status: 200,
        body: { ...ACCESS, team_leads: [...ACCESS.team_leads, demoLead] },
      },
    });
    renderWithProviders(<App />, { route: "/app/control?tab=apps" });
    const demoRow = (await screen.findByText("Anthropic API")).closest("tr") as HTMLElement;
    expect(within(demoRow).getByText("DEMO")).toBeInTheDocument();
    expect(within(demoRow).queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
    const realRow = screen.getByText("OpenAI API").closest("tr") as HTMLElement;
    expect(within(realRow).getByRole("button", { name: "Edit" })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("tab", { name: "Access" }));
    expect(await screen.findByText("Sees Support Tools")).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "Teams for support-lead@demo.example" })).toBeNull();
    expect(screen.getByRole("group", { name: "Teams for lead@example.com" })).toBeInTheDocument();
  });

  it("gives team leads no organization-wide views and says what they see", async () => {
    mockApi({
      ...routes("team_lead"),
      "GET /api/v1/spend/summary": { status: 500, body: { detail: "not needed" } },
    });
    renderWithProviders(<App />, { route: "/app/cost" });
    expect(await screen.findByText(/As a team lead you see spend only/)).toBeInTheDocument();
    const nav = screen.getByRole("navigation", { name: "Main" });
    expect(within(nav).queryByText("Visibility")).not.toBeInTheDocument();
    expect(within(nav).queryByText("Asset Graph")).not.toBeInTheDocument();
    expect(within(nav).getByText("Cost")).toBeInTheDocument();
  });
});
