import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { App } from "../../App.tsx";
import type {
  RoiAssumptions,
  RoiAssumptionsHistory,
  RoiEstimate,
  UnitMetrics,
} from "../../lib/api.ts";
import { ME_OWNER, meWithRole, mockApi } from "../../test/mockApi.ts";
import { renderWithProviders } from "../../test/render.tsx";

const METRICS: UnitMetrics = {
  evidence: "measured",
  currency: "USD",
  start: "2026-12-03",
  end: "2026-12-09",
  group_by: "model",
  all_usage: {
    key: null,
    label: "All usage",
    token_cost: "130.50",
    tokens: 26_100_000,
    per_million: "5.00",
  },
  tokens: [
    {
      key: "gpt-5",
      label: "gpt-5",
      token_cost: "100.50",
      tokens: 10_050_000,
      per_million: "10.00",
    },
    { key: "o3", label: "o3", token_cost: "30.00", tokens: 16_050_000, per_million: "1.87" },
  ],
  tools: [
    {
      name: "GitHub Copilot · GitHub",
      subscriptions: ["Copilot Business"],
      seats: 4,
      active_users: 2,
      active_user_days: 9,
      cost: "17.73",
      per_seat: "4.43",
      per_active_user: "8.87",
    },
  ],
  method: "Token-priced cost only.",
};

const V1: RoiAssumptions = {
  version: 1,
  example: false,
  minutes_saved_per_active_day: "20.0",
  loaded_hourly_cost_usd: "60.00",
  note: "Survey, Q3",
  created_at: "2026-12-09T10:00:00Z",
  created_by: "finance@example.com",
};

const ESTIMATE: RoiEstimate = {
  evidence: "estimated",
  data: "measured",
  currency: "USD",
  start: "2026-12-03",
  end: "2026-12-09",
  assumptions: V1,
  formula: "Estimated value = active user-days x minutes saved per active day / 60 x rate.",
  tools: [
    {
      name: "GitHub Copilot · GitHub",
      inputs: [
        { name: "Active user-days", value: "9", source: "measured" },
        { name: "Minutes saved per active day", value: "20.0", source: "assumed" },
        { name: "Loaded hourly cost", value: "60.00", source: "assumed" },
        { name: "Tool cost", value: "17.73", source: "entered" },
      ],
      hours_saved: "3.0",
      value: "180.00",
      cost: "17.73",
      net: "162.27",
      break_even_minutes: "2.0",
    },
  ],
  total_value: "180.00",
  total_cost: "17.73",
  scope: "Covers seat-based tools.",
};

function routes(role = "owner", history: RoiAssumptionsHistory = { current: V1, history: [V1] }) {
  return {
    "GET /api/v1/me": { status: 200, body: role === "owner" ? ME_OWNER : meWithRole(role) },
    "GET /api/v1/roi/unit-metrics": { status: 200, body: METRICS },
    "GET /api/v1/roi/estimate": {
      status: 200,
      body: history.current ? ESTIMATE : { ...ESTIMATE, assumptions: null, tools: [] },
    },
    "GET /api/v1/roi/assumptions": { status: 200, body: history },
  };
}

describe("ROI", () => {
  it("keeps measured unit costs apart from the estimate", async () => {
    mockApi(routes());
    renderWithProviders(<App />, { route: "/app/roi" });
    const measured = (await screen.findByText("Measured unit costs")).closest("section");
    expect(measured).not.toBeNull();
    const m = within(measured as HTMLElement);
    expect(m.getByText("$5.00")).toBeInTheDocument();
    expect(m.getAllByText("$8.87")).toHaveLength(2); // tile and table
    expect(m.queryByText("EST")).not.toBeInTheDocument();

    const estimated = screen.getByRole("region", { name: "Estimated value" });
    const e = within(estimated);
    expect(e.getAllByText("$180.00").length).toBeGreaterThan(0);
    expect(e.getAllByText("EST").length).toBeGreaterThan(1);
    expect(e.getByText("Measured")).toBeInTheDocument();
    expect(e.getAllByText("Your assumption")).toHaveLength(2);
    expect(e.getByText("Subscription price")).toBeInTheDocument();
    expect(e.getByText("Survey, Q3")).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("₹");
  });

  it("asks for the chosen grouping", async () => {
    const calls = mockApi(routes());
    renderWithProviders(<App />, { route: "/app/roi" });
    await userEvent.selectOptions(await screen.findByLabelText("Group by"), "project");
    expect(calls.some((c) => c.path.includes("group_by=project"))).toBe(true);
  });

  it("has no estimate until someone enters assumptions, then saves a new version", async () => {
    const calls = mockApi({
      ...routes("owner", { current: null, history: [] }),
      "PUT /api/v1/roi/assumptions": { status: 200, body: V1 },
    });
    renderWithProviders(<App />, { route: "/app/roi" });
    expect(await screen.findByText("No estimate yet")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Minutes saved per active day"), "20");
    await userEvent.type(screen.getByLabelText("Loaded hourly cost (USD)"), "$1,060");
    await userEvent.click(screen.getByRole("button", { name: "Save as new version" }));
    const put = calls.find((c) => c.method === "PUT");
    expect(put?.body).toEqual({
      minutes_saved_per_active_day: "20",
      loaded_hourly_cost_usd: "1060",
      note: null,
    });
  });

  it("shows viewers the assumptions but not the form", async () => {
    mockApi(routes("viewer"));
    renderWithProviders(<App />, { route: "/app/roi" });
    expect(
      await screen.findByText(/Only owners, admins and finance can change them/),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save as new version" })).not.toBeInTheDocument();
  });
});
