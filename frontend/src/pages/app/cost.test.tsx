import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { App } from "../../App.tsx";
import type {
  Anomalies,
  Breakdown,
  SpendBudget,
  SpendExplanation,
  SpendForecast,
  SpendSummary,
  Subscription,
  Timeseries,
} from "../../lib/api.ts";
import { ME_OWNER, meWithRole, mockApi } from "../../test/mockApi.ts";
import { renderWithProviders } from "../../test/render.tsx";

const FORECAST: SpendForecast = {
  evidence: "estimated",
  period_start: "2026-12-01",
  period_end: "2026-12-31",
  data_through: "2026-12-08",
  actual: "800.00",
  point: "3100.00",
  low: "2900.00",
  high: "3400.00",
  remaining_fixed: "120.00",
  band: "backtest",
  method: "Month to date plus a weighted run rate.",
  backtest: { horizon_days: 7, origins: 40, mape_pct: "4.7" },
};

const BUDGET: SpendBudget = {
  id: "b1",
  name: "All AI",
  scope_type: "org",
  scope_ref: null,
  scope_label: "Whole organization",
  period: "monthly",
  amount: "3000.00",
  thresholds: [50, 80, 100],
  alert_on_forecast: true,
  status: {
    period_start: "2026-12-01",
    period_end: "2026-12-31",
    actual: "800.00",
    used_pct: "26.7",
    forecast: FORECAST,
    forecast_pct: "103.3",
    state: "at_risk",
    crossed: [],
  },
};

const SUMMARY: SpendSummary = {
  evidence: "measured",
  currency: "USD",
  start: "2026-12-03",
  end: "2026-12-09",
  previous_start: "2026-11-26",
  previous_end: "2026-12-02",
  total: "1000.00",
  previous: "900.00",
  usage: "880.00",
  subscriptions: "120.00",
  unattributed: "300.00",
  month_to_date: "800.00",
  forecast: FORECAST,
  budgets: [BUDGET],
  open_anomalies: 1,
};

const SERIES: Timeseries = {
  evidence: "measured",
  group_by: "provider",
  interval: "day",
  series: [
    { key: "openai", label: "OpenAI" },
    { key: "subscription", label: "Subscriptions" },
  ],
  points: [
    { date: "2026-12-08", values: { openai: "100.00", subscription: "17.14" } },
    { date: "2026-12-09", values: { openai: "120.00", subscription: "17.14" } },
  ],
};

const BREAKDOWN: Breakdown = {
  evidence: "measured",
  group_by: "provider",
  start: "2026-12-03",
  end: "2026-12-09",
  previous_start: "2026-11-26",
  previous_end: "2026-12-02",
  total: "1000.00",
  rows: [
    {
      key: "openai",
      label: "OpenAI",
      cost: "880.00",
      previous: "800.00",
      share_pct: "88.0",
      split: { input: "300.00", output: "500.00", cache_read: "30.00", other: "50.00" },
      tokens: 1_200_000,
    },
    {
      key: "subscription",
      label: "Subscriptions",
      cost: "120.00",
      previous: "100.00",
      share_pct: "12.0",
      split: { seat: "120.00" },
      tokens: 0,
    },
  ],
};

const EXPLAIN: SpendExplanation = {
  evidence: "measured",
  base_start: "2026-11-26",
  base_end: "2026-12-02",
  start: "2026-12-03",
  end: "2026-12-09",
  previous: "900.00",
  current: "1000.00",
  change: "100.00",
  effects: {
    volume: "60.00",
    mix: "0.00",
    price: "0.00",
    new: "20.00",
    discontinued: "0.00",
    seats_count: "20.00",
    seats_price: "0.00",
  },
  rounding_residual: "0.00",
  sentence: "Spend rose by $100.00 (+11.1%) compared with the previous 7 days.",
  movers: [{ name: "gpt-4o", previous: "500.00", current: "560.00" }],
  method: "Effects sum exactly to the change.",
};

const ANOMALIES: Anomalies = {
  evidence: "measured",
  start: "2026-12-03",
  end: "2026-12-09",
  method: "Robust z-score.",
  thresholds: { z: "3.5", min_usd: "50.00", min_pct: "10" },
  items: [
    {
      dimension: "model",
      key: "o3",
      label: "o3",
      day: "2026-12-07",
      actual: "400.00",
      baseline: "100.00",
      delta: "300.00",
      z: 6.2,
      direction: "spike",
      status: "open",
      reason: null,
    },
  ],
};

const SUB: Subscription = {
  id: "s1",
  name: "Team chat",
  vendor: "Example vendor",
  plan: null,
  billing_period: "monthly",
  start_date: "2026-01-01",
  end_date: null,
  renewal_date: null,
  department_id: null,
  team_id: null,
  project_id: null,
  owner_label: "Team: Platform",
  integration_id: null,
  synced_seats: null,
  notes: null,
  unit_price: "30.00",
  quantity: 20,
  monthly_cost: "600.00",
  active: true,
  terms: [{ effective_from: "2026-01-01", unit_price: "30.00", quantity: 20 }],
};

function routes(role = "owner") {
  return {
    "GET /api/v1/me": { status: 200, body: role === "owner" ? ME_OWNER : meWithRole(role) },
    "GET /api/v1/spend/summary": { status: 200, body: SUMMARY },
    "GET /api/v1/spend/timeseries": { status: 200, body: SERIES },
    "GET /api/v1/spend/breakdown": { status: 200, body: BREAKDOWN },
    "GET /api/v1/spend/explain": { status: 200, body: EXPLAIN },
    "GET /api/v1/spend/anomalies": { status: 200, body: ANOMALIES },
    "GET /api/v1/budgets": { status: 200, body: [BUDGET] },
    "GET /api/v1/subscriptions": { status: 200, body: [SUB] },
  };
}

describe("Cost", () => {
  it("shows totals, the forecast with its error, the token split and why spend changed", async () => {
    mockApi(routes());
    renderWithProviders(<App />, { route: "/app/cost" });
    expect(await screen.findByText("AI spend")).toBeInTheDocument();
    expect(screen.getByText("$1,000.00")).toBeInTheDocument();
    expect(screen.getByText("+$100.00")).toBeInTheDocument();
    expect(screen.getByText(/typical 7-day error 4.7%/)).toBeInTheDocument();
    expect(screen.queryByText("DEMO")).not.toBeInTheDocument();
    const table = (await screen.findByRole("heading", { name: "Spend by provider" })).closest(
      "section",
    ) as HTMLElement;
    expect(within(table).getByText("$500.00")).toBeInTheDocument(); // output tokens
    expect(within(table).getByText("1.2M tokens")).toBeInTheDocument();
    expect(await screen.findByRole("img", { name: /^Seat count: \+\$20.00/ })).toBeInTheDocument();
    expect(screen.queryByRole("img", { name: /^Stopped/ })).not.toBeInTheDocument();
    expect(screen.getAllByText(EXPLAIN.sentence).length).toBeGreaterThan(0);
    expect(document.body.textContent).not.toContain("₹");
  });

  it("asks for the chosen grouping and spend type", async () => {
    const calls = mockApi(routes());
    renderWithProviders(<App />, { route: "/app/cost" });
    await userEvent.selectOptions(await screen.findByLabelText("Group by"), "model");
    await userEvent.selectOptions(screen.getByLabelText("Spend type"), "usage");
    await screen.findByText("AI spend");
    expect(
      calls.some(
        (c) =>
          c.path.startsWith("/api/v1/spend/breakdown") &&
          c.path.includes("group_by=model") &&
          c.path.includes("source=usage"),
      ),
    ).toBe(true);
  });

  it("creates a budget with thresholds as numbers", async () => {
    const calls = mockApi({
      ...routes(),
      "POST /api/v1/budgets": { status: 201, body: BUDGET },
    });
    renderWithProviders(<App />, { route: "/app/cost?tab=budgets" });
    expect(await screen.findByText("Forecast over budget")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "New budget" }));
    await userEvent.type(screen.getByLabelText("Name"), "Engineering");
    await userEvent.type(screen.getByLabelText("Amount (USD)"), "$5,000");
    await userEvent.clear(screen.getByLabelText("Alert at (% of budget)"));
    await userEvent.type(screen.getByLabelText("Alert at (% of budget)"), "75, 100");
    await userEvent.click(screen.getByRole("button", { name: "Create budget" }));
    const post = calls.find((c) => c.method === "POST");
    expect(post?.body).toMatchObject({
      name: "Engineering",
      scope_type: "org",
      scope_ref: null,
      amount: "5000",
      thresholds: [75, 100],
    });
  });

  it("acknowledges an anomaly", async () => {
    const calls = mockApi({
      ...routes(),
      "PUT /api/v1/spend/anomalies/review": { status: 204 },
    });
    renderWithProviders(<App />, { route: "/app/cost?tab=anomalies" });
    expect(await screen.findByText("Spike")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Acknowledge" }));
    const put = calls.find((c) => c.method === "PUT");
    expect(put?.body).toMatchObject({
      dimension: "model",
      key: "o3",
      day: "2026-12-07",
      status: "acknowledged",
    });
  });

  it("lists subscriptions and hides every write control from viewers", async () => {
    mockApi(routes("viewer"));
    renderWithProviders(<App />, { route: "/app/cost?tab=subscriptions" });
    expect(await screen.findByText("Team chat")).toBeInTheDocument();
    expect(screen.getByText("Team: Platform")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add subscription" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Delete" })).not.toBeInTheDocument();
  });

  it("shows open alerts in the header", async () => {
    const calls = mockApi({
      ...routes(),
      "GET /api/v1/alerts": {
        status: 200,
        body: {
          open: 1,
          items: [
            {
              id: "a1",
              kind: "budget_threshold",
              severity: "serious",
              title: "All AI reached 80% of its budget",
              detail: "Spent $2,400.00 of $3,000.00.",
              link: "/app/cost?tab=budgets",
              created_at: "2026-12-09T08:00:00Z",
              acknowledged_at: null,
              email_status: "sent",
            },
          ],
        },
      },
      "POST /api/v1/alerts/a1/acknowledge": { status: 200, body: {} },
    });
    renderWithProviders(<App />, { route: "/app/cost" });
    await userEvent.click(await screen.findByRole("button", { name: "Alerts, 1 open" }));
    expect(screen.getByText("All AI reached 80% of its budget")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Acknowledge" }));
    expect(calls.some((c) => c.path === "/api/v1/alerts/a1/acknowledge")).toBe(true);
  });
});
