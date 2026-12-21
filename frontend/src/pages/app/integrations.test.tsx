import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { App } from "../../App.tsx";
import type { AssetGraph, Integration, Inventory, ProviderInfo } from "../../lib/api.ts";
import { fold } from "../../lib/graph.ts";
import { sumCents, toCents } from "../../lib/money.ts";
import { ME_DEMO, ME_OWNER, NO_DATA, meWithRole, mockApi } from "../../test/mockApi.ts";
import { renderWithProviders } from "../../test/render.tsx";

const KEY = "sk-admin-abcdefghijklmnop1234";

const INTEGRATION: Integration = {
  id: "int-1",
  provider: "openai",
  provider_name: "OpenAI",
  provider_status: "available",
  config: {},
  name: "Production",
  status: "active",
  health: "healthy",
  credential_hint: "1234",
  sync_from: "2026-09-10",
  data_through: "2026-12-08",
  last_attempt_at: "2026-12-09T08:00:00Z",
  last_success_at: "2026-12-09T08:00:00Z",
  last_error: null,
  provider_refreshed_at: null,
  created_at: "2026-12-01T00:00:00Z",
  account: null,
  seats: null,
  reconciliation: {
    window_start: "2026-12-06",
    window_end: "2026-12-08",
    provider_total: "160.50",
    cairn_total: "160.50",
    difference_pct: "0.000",
    within_tolerance: true,
  },
  spend_30d: "1204.37",
  held_out_rows: 0,
};

const BETA = [
  "github_copilot",
  "cursor",
  "azure_openai",
  "aws_bedrock",
  "google_vertex",
  "google_workspace",
];
const PROVIDERS: ProviderInfo[] = (
  ["openai", "anthropic", ...BETA] as ProviderInfo["provider"][]
).map((provider) => ({
  provider,
  name: provider,
  status: BETA.includes(provider) ? "beta" : "available",
  usable: true,
  note: null,
  setup:
    provider === "aws_bedrock"
      ? { external_id: "cairn-org-1", principal_arn: "arn:aws:iam::999999999999:root" }
      : {},
}));
const PROVIDERS_ROUTE = { "GET /api/v1/integrations/providers": { status: 200, body: PROVIDERS } };

const ATTRIBUTION = {
  "GET /api/v1/external-entities": { status: 200, body: [] },
  "GET /api/v1/attribution-rules": { status: 200, body: [] },
  "GET /api/v1/projects": { status: 200, body: [] },
};

describe("Integrations", () => {
  it("connects a provider with a masked key that is cleared when rejected", async () => {
    const calls = mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/integrations": { status: 200, body: [] },
      ...PROVIDERS_ROUTE,
      "POST /api/v1/integrations": {
        status: 400,
        body: { detail: "OpenAI rejected the key. Check that it is an Admin key." },
      },
    });
    renderWithProviders(<App />, { route: "/app/integrations" });
    const keyField = await screen.findByLabelText("OpenAI Admin key");
    expect(keyField).toHaveAttribute("type", "password");
    await userEvent.type(keyField, KEY);
    await userEvent.click(screen.getByRole("button", { name: /Check admin key and connect/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("rejected the key");
    expect(keyField).toHaveValue("");
    const post = calls.find((c) => c.method === "POST");
    expect(post?.body).toMatchObject({ provider: "openai", api_key: KEY, backfill_days: 90 });
  });

  it("warns when the key is not an Admin key", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/integrations": { status: 200, body: [] },
      ...PROVIDERS_ROUTE,
    });
    renderWithProviders(<App />, { route: "/app/integrations" });
    await userEvent.selectOptions(await screen.findByLabelText("Provider"), "anthropic");
    await userEvent.type(screen.getByLabelText("Anthropic Admin API key"), "sk-ant-api03-xyz");
    expect(screen.getByText(/Admin keys start with sk-ant-admin/)).toBeInTheDocument();
    expect(screen.getByText(/January 1, 2026/)).toBeInTheDocument();
  });

  it("shows health, the key hint and reconciliation, and never the key", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/integrations": { status: 200, body: [INTEGRATION] },
      ...ATTRIBUTION,
    });
    renderWithProviders(<App />, { route: "/app/integrations" });
    expect(await screen.findByText("OpenAI · Production")).toBeInTheDocument();
    expect(screen.getByText("Healthy")).toBeInTheDocument();
    expect(screen.getByText("…1234")).toBeInTheDocument();
    expect(screen.getByText("Reconciled")).toBeInTheDocument();
    expect(screen.getByText("$1,204.37")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Sync now/ })).toBeInTheDocument();
    expect(document.body.textContent).not.toContain(KEY);
  });

  it("is read-only for finance and explains failures", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: meWithRole("finance") },
      "GET /api/v1/integrations": {
        status: 200,
        body: [
          {
            ...INTEGRATION,
            health: "failing",
            last_error: "OpenAI rejected the key. It may have been revoked.",
            reconciliation: null,
          },
        ],
      },
      ...ATTRIBUTION,
    });
    renderWithProviders(<App />, { route: "/app/integrations" });
    expect((await screen.findAllByText("Failing")).length).toBe(2); // panel and top bar
    expect(screen.getByText(/may have been revoked/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Sync now/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Connect a provider/ })).not.toBeInTheDocument();
  });

  it("labels beta connectors and sends their settings", async () => {
    const calls = mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/integrations": { status: 200, body: [] },
      ...PROVIDERS_ROUTE,
      "POST /api/v1/integrations": { status: 400, body: { detail: "Azure rejected it." } },
    });
    renderWithProviders(<App />, { route: "/app/integrations" });
    const select = await screen.findByLabelText("Provider");
    await waitFor(() =>
      expect(
        within(select).getByRole("option", { name: "Azure OpenAI (beta)" }),
      ).toBeInTheDocument(),
    );
    expect(within(select).getByRole("option", { name: "OpenAI" })).toBeInTheDocument();
    await userEvent.selectOptions(select, "azure_openai");
    expect(screen.getByText(/Beta: not yet validated on a real account/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Directory (tenant) ID"), "tenant-1");
    await userEvent.type(screen.getByLabelText("Application (client) ID"), "client-1");
    await userEvent.type(screen.getByLabelText("Scope"), "subscriptions/sub-1");
    const secret = screen.getByLabelText("Client secret value");
    expect(secret).toHaveAttribute("type", "password");
    await userEvent.type(secret, "secret-value-1234");
    await userEvent.click(screen.getByRole("button", { name: /Check client secret and connect/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Azure rejected it.");
    expect(secret).toHaveValue("");
    const post = calls.find((c) => c.method === "POST");
    expect(post?.body).toMatchObject({
      provider: "azure_openai",
      api_key: "secret-value-1234",
      config: {
        tenant_id: "tenant-1",
        client_id: "client-1",
        scope: "subscriptions/sub-1",
        resource_type: "microsoft.cognitiveservices/accounts",
      },
    });
  });

  it("shows the AWS external ID and trust policy", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/integrations": { status: 200, body: [] },
      ...PROVIDERS_ROUTE,
    });
    renderWithProviders(<App />, { route: "/app/integrations" });
    const select = await screen.findByLabelText("Provider");
    await waitFor(() =>
      expect(
        within(select).getByRole("option", { name: "AWS Bedrock (beta)" }),
      ).toBeInTheDocument(),
    );
    await userEvent.selectOptions(select, "aws_bedrock");
    expect(screen.getByText("cairn-org-1")).toBeInTheDocument();
    expect(document.querySelector("pre")?.textContent).toContain('"sts:ExternalId": "cairn-org-1"');
    expect(document.querySelector("pre")?.textContent).toContain("arn:aws:iam::999999999999:root");
  });

  it("marks a beta integration and shows its settings", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/integrations": {
        status: 200,
        body: [
          {
            ...INTEGRATION,
            provider: "google_vertex",
            provider_name: "Google Vertex AI",
            provider_status: "beta",
            config: { table: "acme.billing.gcp_billing_export_v1_X" },
            credential_hint: "abcd",
            reconciliation: null,
          },
        ],
      },
      ...ATTRIBUTION,
    });
    renderWithProviders(<App />, { route: "/app/integrations" });
    expect(await screen.findByText("Google Vertex AI · Production")).toBeInTheDocument();
    expect(screen.getByText("Beta")).toBeInTheDocument();
    expect(screen.getByText("acme.billing.gcp_billing_export_v1_X")).toBeInTheDocument();
    expect(screen.getByText("Billing export table")).toBeInTheDocument();
  });

  it("tells a viewer the page is not in their role, without asking the API", async () => {
    const calls = mockApi({ "GET /api/v1/me": { status: 200, body: meWithRole("viewer") } });
    renderWithProviders(<App />, { route: "/app/integrations" });
    expect(
      await screen.findByText("Integrations are not visible to your role"),
    ).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Integrations" })).not.toBeInTheDocument();
    expect(calls.some((c) => c.path === "/api/v1/integrations")).toBe(false);
  });

  it("does not offer connecting in the demo workspace", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: ME_DEMO },
      "GET /api/v1/integrations": { status: 200, body: [] },
    });
    renderWithProviders(<App />, { route: "/app/integrations" });
    expect(await screen.findByText(/cannot connect, sync or change providers/)).toBeInTheDocument();
    expect(screen.queryByLabelText(/Admin key/)).not.toBeInTheDocument();
  });

  it("shows demo integrations labelled and read-only", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: ME_DEMO },
      "GET /api/v1/integrations": {
        status: 200,
        body: [{ ...INTEGRATION, name: "OpenAI (demo)" }],
      },
      ...ATTRIBUTION,
    });
    renderWithProviders(<App />, { route: "/app/integrations" });
    expect(await screen.findByText("OpenAI (demo)")).toBeInTheDocument();
    expect(screen.queryByText("OpenAI · OpenAI (demo)")).not.toBeInTheDocument();
    expect(screen.getAllByText("DEMO").length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: "Sync now" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Disconnect" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Connect a provider/ })).not.toBeInTheDocument();
  });
});

describe("Overview with a provider connected", () => {
  it("says the first sync is running instead of showing no data", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/overview": {
        status: 200,
        body: {
          ...NO_DATA,
          integrations: [
            {
              provider: "OpenAI · Production",
              status: "syncing",
              last_synced_at: "2026-12-09T08:00:00Z",
            },
          ],
        },
      },
    });
    renderWithProviders(<App />, { route: "/app/overview" });
    expect(await screen.findByText("The first sync is running")).toBeInTheDocument();
    expect(screen.queryByText(/\$\d/)).not.toBeInTheDocument();
  });
});

const GRAPH: AssetGraph = {
  evidence: "measured",
  currency: "USD",
  start: "2026-11-10",
  end: "2026-12-09",
  total: "100.00",
  nodes: [
    { id: "i:1", column: 0, label: "OpenAI", detail: "Production", spend: "100.00" },
    ...Array.from({ length: 10 }, (_, k) => ({
      id: `s:${k}`,
      column: 1,
      label: `Project ${k}`,
      detail: "project",
      spend: "10.00",
    })),
    { id: "k:none", column: 2, label: "No API key", detail: null, spend: "100.00" },
    { id: "m:gpt", column: 3, label: "gpt-4o", detail: null, spend: "100.00" },
    { id: "p:unattributed", column: 4, label: "Unattributed", detail: null, spend: "100.00" },
  ],
  edges: [
    ...Array.from({ length: 10 }, (_, k) => ({ source: "i:1", target: `s:${k}`, spend: "10.00" })),
    ...Array.from({ length: 10 }, (_, k) => ({
      source: `s:${k}`,
      target: "k:none",
      spend: "10.00",
    })),
    { source: "k:none", target: "m:gpt", spend: "100.00" },
    { source: "m:gpt", target: "p:unattributed", spend: "100.00" },
  ],
};

describe("Asset Graph", () => {
  it("folds small nodes into Other without changing any column total", () => {
    const { nodes, edges } = fold(GRAPH);
    const projects = nodes.filter((n) => n.column === 1);
    expect(projects).toHaveLength(8);
    expect(projects.at(-1)?.label).toBe("Other (3)");
    for (let c = 0; c < 5; c++) {
      const total = nodes.filter((n) => n.column === c).reduce((s, n) => s + n.cents, 0n);
      expect(total).toBe(toCents(GRAPH.total));
    }
    const intoOther = edges.filter((e) => e.target === "other:1");
    expect(intoOther).toHaveLength(1);
    expect(intoOther[0]?.cents).toBe(3000n);
  });

  it("renders the graph with a table view", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/asset-graph": { status: 200, body: GRAPH },
    });
    renderWithProviders(<App />, { route: "/app/graph" });
    expect(await screen.findByText(/Where \$100.00 went/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "View as table" }));
    const table = screen.getByRole("table");
    expect(within(table).getAllByText("Unattributed").length).toBeGreaterThan(0);
    const amounts = within(table)
      .getAllByRole("row")
      .slice(1)
      .map((r) => r.lastElementChild?.textContent?.replace(/[$,]/g, "") ?? "0");
    expect(sumCents(amounts)).toBe(toCents("400.00")); // four column gaps of $100
  });
});

describe("Visibility", () => {
  it("lists models and keys from measured data", async () => {
    const inventory: Inventory = {
      evidence: "measured",
      currency: "USD",
      start: "2026-11-10",
      end: "2026-12-09",
      models: [
        {
          provider: "Anthropic",
          model: "claude-opus-5-5",
          spend: "812.40",
          input_tokens: 1_250_000,
          output_tokens: 300_000,
          cache_tokens: 0,
          requests: 4200,
          first_seen: "2026-11-10",
          last_seen: "2026-12-08",
        },
      ],
      assets: [
        {
          id: "e1",
          provider: "Anthropic",
          integration: "Main",
          kind: "api_key",
          name: "prod-backend",
          external_id: "apikey_1",
          hint: "igAA",
          status: "active",
          discovered: false,
          spend: "812.40",
          project: null,
        },
      ],
    };
    mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/inventory": { status: 200, body: inventory },
    });
    renderWithProviders(<App />, { route: "/app/visibility" });
    expect(await screen.findByText("claude-opus-5-5")).toBeInTheDocument();
    expect(screen.getByText("1,250,000")).toBeInTheDocument();
    expect(screen.getByText("prod-backend")).toBeInTheDocument();
    expect(screen.getByText("Not listed")).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByText("$812.40")).toHaveLength(2));
  });
});
