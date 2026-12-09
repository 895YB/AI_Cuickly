import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { App } from "../../App.tsx";
import type { ModelLab, ModelPrice, Recommendation, Recommendations } from "../../lib/api.ts";
import { ME_OWNER, meWithRole, mockApi } from "../../test/mockApi.ts";
import { renderWithProviders } from "../../test/render.tsx";

const SEATS: Recommendation = {
  id: "r1",
  rule: "unused_seats",
  rule_label: "Unused seats",
  title: "Reclaim 2 unused GitHub Copilot · GitHub seats",
  kind: "savings",
  confidence: "high",
  est_monthly_savings: "38.00",
  formula: "unused seats × seat price per month",
  assumptions: [
    { name: "Unused seats", value: "2", source: "GitHub Copilot: no activity for 30 days" },
    {
      name: "Seat price per month",
      value: "$19.00",
      source: "Subscription “Copilot Business” (entered)",
    },
  ],
  evidence: [
    { label: "bob", detail: "Last active 2026-10-25" },
    { label: "carol", detail: "No recorded activity, assigned 2026-10-10" },
  ],
  evidence_hidden: 0,
  status: "open",
  still_applies: true,
  reason: null,
  baseline_monthly_cost: "76.00",
  current_monthly_cost: "76.00",
  measured_change: "0.00",
  realized_monthly_savings: null,
  trackable: true,
  decided_by: null,
  decided_at: null,
  first_seen_at: "2026-12-01T00:00:00Z",
};
const KEYS: Recommendation = {
  ...SEATS,
  id: "r2",
  rule: "idle_keys",
  rule_label: "Idle API keys",
  title: "1 API key unused for 30 days in OpenAI · main",
  kind: "hygiene",
  est_monthly_savings: null,
  formula: "keys with no usage in the last N days (security hygiene, not a saving)",
  assumptions: [{ name: "Idle keys", value: "1", source: "OpenAI · main" }],
  evidence: [{ label: "old key", detail: "Last used 2026-09-01" }],
  trackable: false,
  baseline_monthly_cost: null,
  current_monthly_cost: null,
};
const RECS: Recommendations = {
  evidence: "measured",
  window_start: "2026-11-09",
  window_end: "2026-12-08",
  totals: {
    open_savings: "38.00",
    open_savings_low: "0.00",
    open_count: 2,
    accepted_savings: "0.00",
    realized_savings: "0.00",
    unpriced: 0,
  },
  counts: { open: 2 },
  items: [SEATS, KEYS],
};
const PRICE: ModelPrice = {
  id: "p1",
  provider: "openai",
  provider_label: "OpenAI",
  model: "o3",
  family: null,
  input_per_m: "$10.00",
  output_per_m: "$40.00",
  cache_read_per_m: null,
  cache_write_per_m: null,
  source_url: "https://example.com/pricing",
  checked_on: "2026-08-01",
  age_days: 130,
  updated_by: "owner@example.com",
  updated_at: "2026-08-01T00:00:00Z",
};
const LAB: ModelLab = {
  evidence: "measured",
  window_start: "2026-11-09",
  window_end: "2026-12-08",
  rows: [
    {
      provider: "openai",
      provider_label: "OpenAI",
      model: "o3",
      in_use: true,
      tokens: { input: 90000, output: 30000 },
      measured_cost: "30.15",
      measured_per_m: { input: "335.00" },
      catalog: PRICE,
      catalog_cost: "2.10",
      catalog_gap: "28.05",
    },
  ],
  quality: "Not measured. Connect evaluations to compare quality.",
  latency: "Not measured. Connect OpenTelemetry traces to compare latency.",
};

function routes(role = "owner") {
  return {
    "GET /api/v1/me": { status: 200, body: role === "owner" ? ME_OWNER : meWithRole(role) },
    "GET /api/v1/recommendations": { status: 200, body: RECS },
    "GET /api/v1/model-prices": { status: 200, body: [PRICE] },
    "GET /api/v1/optimization/models": { status: 200, body: LAB },
  };
}

describe("Optimization", () => {
  it("shows each recommendation's formula, inputs, sources and evidence", async () => {
    mockApi(routes());
    renderWithProviders(<App />, { route: "/app/optimization" });
    const card = (await screen.findByRole("article", { name: SEATS.title })) as HTMLElement;
    expect(within(card).getByText("$38.00")).toBeInTheDocument();
    expect(within(card).getByText("EST")).toBeInTheDocument();
    expect(within(card).getByText("Subscription “Copilot Business” (entered)")).toBeInTheDocument();
    expect(within(card).getByText("unused seats × seat price per month")).toBeInTheDocument();
    expect(within(card).getByText("carol")).toBeInTheDocument();
    expect(within(card).getByText(/Records a decision only/)).toBeInTheDocument();
    const keys = screen.getByRole("article", { name: KEYS.title });
    expect(within(keys).getByText("Security hygiene")).toBeInTheDocument();
    expect(within(keys).queryByText("EST")).not.toBeInTheDocument();
  });

  it("accepts, and asks for a reason before dismissing", async () => {
    const calls = mockApi({
      ...routes(),
      "POST /api/v1/recommendations/r1/actions": {
        status: 200,
        body: { ...SEATS, status: "accepted" },
      },
    });
    renderWithProviders(<App />, { route: "/app/optimization" });
    const card = (await screen.findByRole("article", { name: SEATS.title })) as HTMLElement;
    await userEvent.click(within(card).getByRole("button", { name: "Mark accepted" }));
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ action: "accept" });
    await userEvent.click(within(card).getByRole("button", { name: "Dismiss…" }));
    const submit = within(card).getByRole("button", { name: "Dismiss" });
    expect(submit).toBeDisabled();
    await userEvent.type(within(card).getByLabelText("Why dismiss it?"), "New hires");
    await userEvent.click(submit);
    expect(calls.filter((c) => c.method === "POST").at(-1)?.body).toEqual({
      action: "dismiss",
      reason: "New hires",
    });
  });

  it("filters by rule", async () => {
    const calls = mockApi(routes());
    renderWithProviders(<App />, { route: "/app/optimization" });
    await screen.findByRole("article", { name: SEATS.title });
    await userEvent.selectOptions(screen.getByLabelText("Rule"), "idle_keys");
    expect(calls.some((c) => c.path === "/api/v1/recommendations?rule=idle_keys")).toBe(true);
  });

  it("gives viewers no decision buttons", async () => {
    mockApi(routes("viewer"));
    renderWithProviders(<App />, { route: "/app/optimization" });
    const card = (await screen.findByRole("article", { name: SEATS.title })) as HTMLElement;
    expect(within(card).queryByRole("button", { name: "Mark accepted" })).not.toBeInTheDocument();
  });

  it("compares measured cost with the entered list price and invents no quality", async () => {
    mockApi(routes());
    renderWithProviders(<App />, { route: "/app/optimization?tab=models" });
    expect(await screen.findByText("$30.15")).toBeInTheDocument();
    expect(screen.getByText("$2.10")).toBeInTheDocument();
    expect(screen.getByText("Checked 130 days ago")).toBeInTheDocument();
    expect(screen.getAllByText("Not measured").length).toBe(2);
  });

  it("adds a price with its source and date", async () => {
    const calls = mockApi({
      ...routes(),
      "POST /api/v1/model-prices": { status: 201, body: PRICE },
    });
    renderWithProviders(<App />, { route: "/app/optimization?tab=prices" });
    await userEvent.click(await screen.findByRole("button", { name: "Add a price" }));
    await userEvent.type(screen.getByLabelText("Model"), "o4-mini");
    await userEvent.type(screen.getByLabelText("Input, USD per 1M"), "1.1");
    await userEvent.type(screen.getByLabelText("Output, USD per 1M"), "4.4");
    await userEvent.type(screen.getByLabelText("Source page (https)"), "https://example.com/p");
    await userEvent.click(screen.getByRole("button", { name: "Save price" }));
    expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({
      provider: "openai",
      model: "o4-mini",
      input_per_m: "1.1",
      output_per_m: "4.4",
      cache_read_per_m: null,
      source_url: "https://example.com/p",
    });
  });
});
