import { vi } from "vitest";

type Handler = (init: RequestInit | undefined) => { status: number; body?: unknown };
export type Calls = {
  method: string;
  path: string;
  headers: Record<string, string>;
  body: unknown;
}[];

/** Route fetch() calls by "METHOD /path" (query string ignored). Unknown routes fail loudly. */
export function mockApi(
  routes: Record<string, Handler | { status: number; body?: unknown }>,
): Calls {
  const calls: Calls = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = new URL(String(input), "http://localhost");
    const method = (init?.method ?? "GET").toUpperCase();
    const key = `${method} ${url.pathname}`;
    const headers = (init?.headers ?? {}) as Record<string, string>;
    const body = typeof init?.body === "string" ? JSON.parse(init.body) : init?.body;
    calls.push({ method, path: url.pathname + url.search, headers, body });
    // The header's alerts bell asks on every app page; tests that care mock it themselves.
    const route =
      routes[key] ?? (key === "GET /api/v1/alerts" ? { status: 200, body: NO_ALERTS } : undefined);
    if (!route) throw new Error(`Unmocked request: ${key}`);
    const result = typeof route === "function" ? route(init) : route;
    if (result.status === 204) return new Response(null, { status: 204 });
    return new Response(JSON.stringify(result.body ?? null), { status: result.status });
  });
  return calls;
}

const NO_ALERTS = { open: 0, items: [] };

export const ME_OWNER = {
  id: "u1",
  email: "owner@example.com",
  name: "Olive Owner",
  memberships: [
    { org_id: "org-a", org_name: "Acme", org_slug: "acme-1", role: "owner", is_demo: false },
  ],
};

export function meWithRole(role: string) {
  return { ...ME_OWNER, memberships: [{ ...ME_OWNER.memberships[0], role }] };
}

export const NO_DATA = {
  evidence: "none",
  currency: "USD",
  start: "2026-11-10",
  end: "2026-12-09",
  previous_start: "2026-10-11",
  previous_end: "2026-11-09",
  providers: [],
  totals: null,
  daily: [],
  forecast: null,
  budget: null,
  attribution: null,
  explanation: null,
  top_movers: [],
  alerts: [],
  integrations: [],
};

export const ME_DEMO = {
  ...ME_OWNER,
  memberships: [
    {
      org_id: "org-d",
      org_name: "Demo workspace",
      org_slug: "demo-1",
      role: "owner",
      is_demo: true,
    },
  ],
};

export const DEMO_OVERVIEW = {
  ...NO_DATA,
  evidence: "demo",
  providers: ["OpenAI", "Anthropic", "Google"],
  totals: { current: "1200.00", previous: "1000.00" },
  daily: [
    {
      date: "2026-12-08",
      by_provider: { OpenAI: "300.00", Anthropic: "200.00", Google: "100.00" },
    },
    {
      date: "2026-12-09",
      by_provider: { OpenAI: "350.00", Anthropic: "150.00", Google: "100.00" },
    },
  ],
  forecast: {
    month: "2026-12",
    month_to_date: "5000.00",
    projected: "61400.50",
    low: "58000.00",
    high: "64999.99",
    method: "Trailing average.",
  },
  budget: { month: "2026-12", amount: "60000.00", month_to_date: "42600.00" },
  attribution: { attributed: "1104.00", unattributed: "96.00" },
  explanation: {
    previous: "1000.00",
    current: "1200.00",
    volume: "150.00",
    mix: "-20.00",
    price: "-30.00",
    new: "100.00",
    sentence:
      "Spend rose $200.00 (20.0%) compared with the previous 2 days. The largest driver was token volume (+$150.00).",
  },
  top_movers: [{ name: "Support Assistant", current: "500.00", previous: "300.00" }],
  alerts: [
    { severity: "serious", title: "Google data is stale", detail: "Last sync 26 hours ago." },
  ],
  integrations: [{ provider: "Google", status: "stale", last_synced_at: "2026-12-08T10:00:00Z" }],
};
