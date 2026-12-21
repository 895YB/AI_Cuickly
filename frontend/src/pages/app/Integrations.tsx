import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { KeyRound, Plus, RefreshCw } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import { Chip, EvidenceChip, StatusChip } from "../../components/chips.tsx";
import { Banner } from "../../components/states.tsx";
import {
  Button,
  Empty,
  ErrorNote,
  Loading,
  PageHeader,
  Section,
  Select,
  Table,
  TextInput,
  cell,
} from "../../components/ui.tsx";
import {
  api,
  type AttributionRule,
  type EntityKind,
  type ExternalEntity,
  type Integration,
  type Project,
  type Provider,
  type ProviderInfo,
  type SyncRun,
} from "../../lib/api.ts";
import { formatAmount } from "../../lib/money.ts";
import { NAV } from "../../lib/nav.ts";
import { can } from "../../lib/permissions.ts";
import { NoAccess } from "../../components/NoAccess.tsx";
import { useSession } from "../../lib/sessionContext.ts";
import { timeAgo } from "../../lib/time.ts";
import { ProviderLogo } from "../../components/ProviderLogo.tsx";

const QUESTION = NAV.find((n) => n.to === "/app/integrations")?.question ?? "";

/** Everything derived from synced data goes stale when an integration changes. */
function refreshAll(qc: QueryClient) {
  for (const key of [
    "integrations",
    "integration-runs",
    "external-entities",
    "attribution-rules",
    "overview",
    "inventory",
    "asset-graph",
    "adoption",
  ])
    void qc.invalidateQueries({ queryKey: [key] });
}

export function Integrations() {
  const session = useSession();
  const canRead = can(session.currentOrg?.role, "integrations:read");
  const canWrite = can(session.currentOrg?.role, "integrations:write");
  const isDemo = session.currentOrg?.is_demo ?? false;
  const [connecting, setConnecting] = useState(false);
  const integrations = useQuery({
    queryKey: ["integrations"],
    queryFn: () => api<Integration[]>("/api/v1/integrations"),
    enabled: canRead,
    // Poll while a first sync is running, so the page updates by itself.
    refetchInterval: (q) => (q.state.data?.some((i) => i.health === "syncing") ? 5000 : false),
  });
  const list = integrations.data ?? [];
  const showForm = canWrite && !isDemo && (connecting || (integrations.isSuccess && !list.length));
  if (!canRead) return <NoAccess what="Integrations" />;

  return (
    <div className="flex max-w-5xl flex-col gap-8">
      <PageHeader
        title="Integrations"
        question={QUESTION}
        actions={
          canWrite &&
          !isDemo &&
          list.length > 0 &&
          !connecting && (
            <Button variant="primary" onClick={() => setConnecting(true)}>
              <Plus aria-hidden="true" className="size-4" /> Connect a provider
            </Button>
          )
        }
      />
      {isDemo && (
        <Banner kind="demo">
          These integrations are invented demo data, consistent with the demo spend pages. The demo
          workspace cannot connect, sync or change providers; switch to your own organization to
          connect one.
        </Banner>
      )}
      <ErrorNote error={integrations.error} onRetry={() => void integrations.refetch()} />
      {showForm && (
        <ConnectForm
          onDone={() => setConnecting(false)}
          onCancel={list.length ? () => setConnecting(false) : undefined}
        />
      )}
      {integrations.isPending ? (
        <Loading />
      ) : (
        integrations.isSuccess &&
        !list.length &&
        !canWrite && (
          <Empty title="No providers connected yet">
            Ask an owner or admin of this organization to connect a provider.
          </Empty>
        )
      )}
      {list.map((i) => (
        <IntegrationPanel key={i.id} integration={i} canWrite={canWrite && !isDemo} demo={isDemo} />
      ))}
      {list.length > 0 && <Attribution canWrite={canWrite && !isDemo} />}
    </div>
  );
}

type Field = {
  key: string;
  label: string;
  placeholder?: string;
  hint: string;
  required?: boolean;
  defaultValue?: string;
};

type Help = {
  label: string; // the secret's name
  short: string; // short form, for buttons
  where: string;
  prefixes: string[]; // expected starts of the secret; empty means no check
  wrong: string;
  name: string;
  reads: string; // what Cairn reads, shown before connecting
  fields?: Field[]; // non-secret settings
  keyFile?: boolean; // the secret is a JSON key file
  notes?: string;
  spend: boolean; // reports money
};

const KEY_HELP: Record<Provider, Help> = {
  openai: {
    label: "OpenAI Admin key",
    short: "Admin key",
    where: "Create one at platform.openai.com → Settings → Organization → Admin keys.",
    prefixes: ["sk-admin-"],
    wrong: "Admin keys start with sk-admin-. A regular API key cannot read usage.",
    name: "OpenAI",
    reads:
      "Cairn reads usage, cost, projects and API key names. It never sends prompts and never changes anything in your account. Admin keys can do more than Cairn uses, so create one only for Cairn and revoke it if you disconnect.",
    spend: true,
  },
  anthropic: {
    label: "Anthropic Admin API key",
    short: "Admin key",
    where: "Create one at the Claude Console → Settings → Admin keys.",
    prefixes: ["sk-ant-admin"],
    wrong: "Admin keys start with sk-ant-admin. A regular API key cannot read usage.",
    name: "Anthropic",
    reads:
      "Cairn reads usage, cost, workspaces and API key names. It never sends prompts and never changes anything in your account. Admin keys can do more than Cairn uses, so create one only for Cairn and revoke it if you disconnect.",
    notes:
      "Anthropic's cost API reports from January 1, 2026 and at most 364 days back, so older history is not available.",
    spend: true,
  },
  github_copilot: {
    label: "GitHub personal access token",
    short: "Token",
    where:
      "An organization owner creates a classic token with the read:org scope (GitHub → Settings → Developer settings → Personal access tokens).",
    prefixes: ["ghp_", "github_pat_"],
    wrong: "GitHub tokens start with ghp_ or github_pat_.",
    name: "GitHub Copilot",
    reads:
      "Cairn reads Copilot seat assignments and the daily per-user usage report. It never reads code or prompts and never changes seats. Create the token only for Cairn and revoke it if you disconnect.",
    notes:
      "GitHub keeps daily Copilot usage reports from October 10, 2025, for about a year. The organization's \"Copilot usage metrics\" policy must be enabled, and each day's report appears the next day.",
    spend: false,
  },
  cursor: {
    label: "Cursor Admin API key",
    short: "Admin key",
    where:
      "A team admin creates one in the Cursor dashboard → Settings → Advanced → Admin API keys. Billing data needs a key with a read or admin scope.",
    prefixes: [],
    wrong: "",
    name: "Cursor",
    reads:
      "Cairn reads team members, each member's daily usage counts and the team's billing items. It never reads code or prompts and never changes the team. Only on-demand charges count as spend: usage included in seats is covered by the seat price you enter as a subscription.",
    notes:
      "Cursor is now called Grok Build; the Admin API is unchanged. Cursor asks for at most one poll an hour, which is how often Cairn syncs. People are matched by email.",
    spend: true,
  },
  azure_openai: {
    label: "Client secret value",
    short: "Client secret",
    where:
      "Create an app registration in Microsoft Entra ID, add a client secret, and give the app the Cost Management Reader role on the subscription.",
    prefixes: [],
    wrong: "",
    name: "Azure OpenAI",
    reads:
      "Cairn reads daily cost from Azure Cost Management for one subscription or resource group, filtered to one resource type and grouped by resource group. It reads no prompts and changes nothing.",
    fields: [
      {
        key: "tenant_id",
        label: "Directory (tenant) ID",
        placeholder: "00000000-0000-0000-0000-000000000000",
        hint: "On the app registration's overview page.",
        required: true,
      },
      {
        key: "client_id",
        label: "Application (client) ID",
        placeholder: "00000000-0000-0000-0000-000000000000",
        hint: "On the app registration's overview page.",
        required: true,
      },
      {
        key: "scope",
        label: "Scope",
        placeholder: "subscriptions/<subscription ID>",
        hint: "A subscription, optionally followed by /resourceGroups/<name>.",
        required: true,
      },
      {
        key: "resource_type",
        label: "Resource type",
        defaultValue: "microsoft.cognitiveservices/accounts",
        hint: "Where Azure OpenAI costs appear. To confirm in Cost analysis on your first sync.",
      },
    ],
    notes:
      "Amounts billed in a currency other than USD are left out of every total and flagged, never converted.",
    spend: true,
  },
  aws_bedrock: {
    label: "IAM role ARN",
    short: "Role",
    where:
      "Create a role Cairn can assume with the trust policy below and permission for ce:GetCostAndUsage and ce:GetDimensionValues. Cairn never holds a long-lived key of yours.",
    prefixes: ["arn:aws:iam::"],
    wrong: "Role ARNs look like arn:aws:iam::123456789012:role/CairnCostReader.",
    name: "AWS Bedrock",
    reads:
      "Cairn reads daily Amazon Bedrock cost by usage type and account from AWS Cost Explorer (unblended, before credits). It reads no prompts and changes nothing. AWS charges a small fee for each Cost Explorer request; a sync makes a few.",
    spend: true,
  },
  google_vertex: {
    label: "Service account JSON key",
    short: "Key",
    where:
      "Create a service account with BigQuery Data Viewer on the billing export dataset and BigQuery Job User on the project, then create a JSON key for it.",
    prefixes: [],
    wrong: "",
    name: "Google Vertex AI",
    reads:
      "Cairn queries your Cloud Billing export in BigQuery for Vertex AI and Gemini cost by SKU and project, net of credits. It reads no prompts and changes nothing.",
    keyFile: true,
    fields: [
      {
        key: "table",
        label: "Billing export table",
        placeholder: "project.dataset.gcp_billing_export_v1_XXXXXX_XXXXXX_XXXXXX",
        hint: "The standard usage cost export. Turn it on under Billing → Billing export.",
        required: true,
      },
      {
        key: "services",
        label: "Services",
        defaultValue: "Vertex AI, Gemini API",
        hint: "Service names as they appear in the export, comma-separated. To confirm on your first sync.",
      },
    ],
    notes:
      "The export starts on the day it is turned on and usually lags about a day. Amounts in a currency other than USD are left out and flagged, never converted.",
    spend: true,
  },
  google_workspace: {
    label: "Service account JSON key",
    short: "Key",
    where:
      "Create a service account, then in the Admin console grant it domain-wide delegation for the scope https://www.googleapis.com/auth/admin.directory.user.readonly only.",
    prefixes: [],
    wrong: "",
    name: "Google Workspace",
    reads:
      'Cairn reads your user directory (names, emails, departments, titles, suspended or not) to fill in People. People without a team join "<Department> (Google Workspace)"; teams you chose by hand are never changed, and nobody is deleted.',
    keyFile: true,
    fields: [
      {
        key: "admin_email",
        label: "Admin to act for",
        placeholder: "admin@your-company.com",
        hint: "A Workspace admin who can read users. Cairn only reads.",
        required: true,
      },
    ],
    spend: false,
  },
};

const PROVIDER_ORDER: Provider[] = [
  "openai",
  "anthropic",
  "github_copilot",
  "cursor",
  "azure_openai",
  "aws_bedrock",
  "google_vertex",
  "google_workspace",
];

function BetaChip() {
  return (
    <Chip title="Built from the provider's current documentation and tested against faithful fakes. Its totals have not yet been checked against a real account's billed spend.">
      Beta
    </Chip>
  );
}

function initialConfig(provider: Provider): Record<string, string> {
  return Object.fromEntries(
    (KEY_HELP[provider].fields ?? []).map((f) => [f.key, f.defaultValue ?? ""]),
  );
}

function ConnectForm({ onDone, onCancel }: { onDone: () => void; onCancel?: () => void }) {
  const qc = useQueryClient();
  const [provider, setProvider] = useState<Provider>("openai");
  const [name, setName] = useState("");
  const [key, setKey] = useState("");
  const [keyFile, setKeyFile] = useState("");
  const [account, setAccount] = useState("");
  const [config, setConfig] = useState<Record<string, string>>({});
  const [days, setDays] = useState(90);
  const providers = useQuery({
    queryKey: ["integration-providers"],
    queryFn: () => api<ProviderInfo[]>("/api/v1/integrations/providers"),
  });
  const info = providers.data?.find((p) => p.provider === provider);
  const help = KEY_HELP[provider];
  const isCopilot = provider === "github_copilot";
  const choose = (next: Provider) => {
    setProvider(next);
    setKey("");
    setKeyFile("");
    setConfig(initialConfig(next));
  };
  const connect = useMutation({
    mutationFn: () =>
      api<Integration>("/api/v1/integrations", {
        method: "POST",
        body: {
          provider,
          name: name.trim() || help.name,
          api_key: key.trim(),
          backfill_days: days,
          ...(isCopilot ? { account: account.trim() } : {}),
          ...(help.fields ? { config } : {}),
        },
      }),
    onSuccess: () => {
      setKey("");
      setKeyFile("");
      refreshAll(qc);
      onDone();
    },
    onError: () => {
      setKey(""); // never keep a rejected secret on screen
      setKeyFile("");
    },
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    connect.mutate();
  };
  const wrongPrefix =
    help.prefixes.length > 0 &&
    key.trim().length > 6 &&
    !help.prefixes.some((prefix) => key.trim().startsWith(prefix));
  const missing = (help.fields ?? []).some((f) => f.required && !config[f.key]?.trim());
  const unusable = info !== undefined && !info.usable;
  return (
    <form
      onSubmit={submit}
      className="flex flex-col gap-4 border border-line p-5"
      autoComplete="off"
    >
      <div>
        <h2 className="flex items-center gap-2 text-sm font-medium">
          Connect a provider {info?.status === "beta" && <BetaChip />}
        </h2>
        <p className="mt-1 text-sm text-muted">{help.reads}</p>
      </div>
      {info?.status === "beta" && (
        <Banner kind="info">
          Beta: not yet validated on a real account. Cairn built this connector from {help.name}'s
          current documentation. If something looks wrong after the first sync, check it against{" "}
          {help.name}'s own console before relying on it.
        </Banner>
      )}
      {unusable && info.note && <Banner kind="stale">{info.note}</Banner>}
      <div className="grid gap-3 sm:grid-cols-2">
        <Select
          label="Provider"
          value={provider}
          onChange={(e) => choose(e.target.value as Provider)}
        >
          {PROVIDER_ORDER.map((p) => {
            const status = providers.data?.find((x) => x.provider === p)?.status;
            return (
              <option key={p} value={p}>
                {KEY_HELP[p].name}
                {status === "beta" ? " (beta)" : ""}
              </option>
            );
          })}
        </Select>
        {isCopilot && (
          <TextInput
            label="GitHub organization"
            required
            maxLength={39}
            spellCheck={false}
            placeholder="your-org"
            value={account}
            onChange={(e) => setAccount(e.target.value)}
            hint="The login in github.com/your-org, for an organization on Copilot Business or Enterprise."
          />
        )}
        <TextInput
          label="Name"
          placeholder={help.name}
          maxLength={120}
          value={name}
          onChange={(e) => setName(e.target.value)}
          hint="To tell several accounts of one provider apart."
        />
        {(help.fields ?? []).map((f) => (
          <TextInput
            key={`${provider}-${f.key}`}
            label={f.label}
            required={f.required}
            maxLength={500}
            spellCheck={false}
            placeholder={f.placeholder}
            value={config[f.key] ?? ""}
            onChange={(e) => setConfig((c) => ({ ...c, [f.key]: e.target.value }))}
            hint={f.hint}
          />
        ))}
        {help.keyFile ? (
          <TextInput
            key={`${provider}-file`}
            label={help.label}
            type="file"
            accept="application/json,.json"
            required
            onChange={(e) => {
              const file = e.target.files?.[0];
              setKeyFile(file?.name ?? "");
              if (!file) return setKey("");
              void file.text().then(setKey);
            }}
            hint={
              keyFile
                ? `${keyFile} is read in your browser and sent once over HTTPS. It is encrypted at rest and never shown again. ${help.where}`
                : `${help.where} The file is encrypted at rest and never shown again.`
            }
          />
        ) : (
          <TextInput
            label={help.label}
            type={provider === "aws_bedrock" ? "text" : "password"}
            required
            minLength={8}
            autoComplete="new-password"
            spellCheck={false}
            value={key}
            onChange={(e) => setKey(e.target.value)}
            hint={
              wrongPrefix
                ? help.wrong
                : `${help.where}${provider === "aws_bedrock" ? "" : " It is encrypted at rest and never shown again."}`
            }
          />
        )}
        <Select
          label="History to import"
          value={String(days)}
          onChange={(e) => setDays(Number(e.target.value))}
        >
          <option value="30">Last 30 days</option>
          <option value="90">Last 90 days</option>
          <option value="180">Last 180 days</option>
          <option value="365">Last 365 days</option>
        </Select>
      </div>
      {provider === "aws_bedrock" && info?.setup.external_id && (
        <AwsTrust externalId={info.setup.external_id} principal={info.setup.principal_arn} />
      )}
      {help.notes && <p className="text-xs text-muted">{help.notes}</p>}
      <ErrorNote error={connect.error} />
      <div className="flex gap-2">
        <Button
          type="submit"
          variant="primary"
          disabled={
            connect.isPending ||
            unusable ||
            missing ||
            !key.trim() ||
            (isCopilot && !account.trim())
          }
        >
          <KeyRound aria-hidden="true" className="size-4" />
          {connect.isPending
            ? `Checking the ${help.short.toLowerCase()}…`
            : `Check ${help.short.toLowerCase()} and connect`}
        </Button>
        {onCancel && (
          <Button variant="ghost" onClick={onCancel}>
            Cancel
          </Button>
        )}
      </div>
    </form>
  );
}

/** The trust policy the customer's role needs: Cairn's principal and this org's external ID. */
function AwsTrust({ externalId, principal }: { externalId: string; principal?: string }) {
  const policy = JSON.stringify(
    {
      Version: "2012-10-17",
      Statement: [
        {
          Effect: "Allow",
          Principal: { AWS: principal ?? "<Cairn's AWS principal: ask your Cairn administrator>" },
          Action: "sts:AssumeRole",
          Condition: { StringEquals: { "sts:ExternalId": externalId } },
        },
      ],
    },
    null,
    2,
  );
  return (
    <div className="flex flex-col gap-2 border-l-2 border-line pl-3 text-sm">
      <p>
        External ID for this organization: <span className="font-mono">{externalId}</span>
      </p>
      <p className="text-xs text-muted">
        Only a request carrying this ID can assume the role, so another Cairn customer cannot point
        Cairn at your account. Trust policy for the role:
      </p>
      <pre className="overflow-x-auto bg-raised p-3 font-mono text-xs">{policy}</pre>
    </div>
  );
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="text-sm">{children}</dd>
    </div>
  );
}

function formatDate(iso: string): string {
  return new Date(`${iso.slice(0, 10)}T00:00:00Z`).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  });
}

function IntegrationPanel({
  integration: i,
  canWrite,
  demo = false,
}: {
  integration: Integration;
  canWrite: boolean;
  demo?: boolean;
}) {
  const qc = useQueryClient();
  const [showRuns, setShowRuns] = useState(false);
  const [rotating, setRotating] = useState(false);
  const path = `/api/v1/integrations/${i.id}`;
  const sync = useMutation({
    mutationFn: () => api(`${path}/sync`, { method: "POST" }),
    onSettled: () => refreshAll(qc),
  });
  const pause = useMutation({
    mutationFn: (paused: boolean) => api(path, { method: "PATCH", body: { paused } }),
    onSettled: () => refreshAll(qc),
  });
  const remove = useMutation({
    mutationFn: () => api(path, { method: "DELETE" }),
    onSettled: () => refreshAll(qc),
  });
  const r = i.reconciliation;
  // "OpenAI (demo)" already names its provider: no "OpenAI · OpenAI (demo)".
  const label = i.name.toLowerCase().startsWith(i.provider_name.toLowerCase())
    ? i.name
    : `${i.provider_name} · ${i.name}`;
  const help = KEY_HELP[i.provider];
  const seatBased = i.seats !== null;

  return (
    <Section
      className="border-t border-line pt-5"
      title={
        <span className="flex flex-wrap items-center gap-3">
          <span className="flex items-center gap-2 text-base">
            <ProviderLogo provider={i.provider} size={20} />
            <span>{label}</span>
          </span>
          {demo && <EvidenceChip evidence="demo" />}
          {i.provider_status === "beta" && <BetaChip />}
          <StatusChip status={i.health} />
        </span>
      }
      aside={
        canWrite && (
          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              onClick={() => sync.mutate()}
              disabled={sync.isPending || i.status === "paused"}
            >
              <RefreshCw aria-hidden="true" className="size-3.5" /> Sync now
            </Button>
            <Button size="sm" onClick={() => setRotating((v) => !v)}>
              Replace {help.short.toLowerCase()}
            </Button>
            <Button
              size="sm"
              onClick={() => pause.mutate(i.status !== "paused")}
              disabled={pause.isPending}
            >
              {i.status === "paused" ? "Resume" : "Pause"}
            </Button>
            <Button
              size="sm"
              variant="danger"
              disabled={remove.isPending}
              onClick={() => {
                if (
                  window.confirm(
                    `Disconnect ${label}? Its synced data is deleted from Cairn. Revoke the ${help.short.toLowerCase()} at the provider as well.`,
                  )
                )
                  remove.mutate();
              }}
            >
              Disconnect
            </Button>
          </div>
        )
      }
    >
      <ErrorNote error={sync.error ?? pause.error ?? remove.error} />
      {i.health === "syncing" && (
        <Banner kind="info">
          The first sync is running. Importing history can take a few minutes; this page updates by
          itself.
        </Banner>
      )}
      {i.health === "failing" && i.last_error && (
        <div role="alert" className="border-l-2 border-critical bg-critical/10 px-3 py-2 text-sm">
          {i.last_error}
        </div>
      )}
      {i.held_out_rows > 0 && (
        <Banner kind="stale">
          {i.held_out_rows} rows from the last sync were not in USD. Cairn does not convert
          currencies, so they are left out of every total.
        </Banner>
      )}
      <dl className="grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-4">
        {i.account && (
          <Fact label="GitHub organization">
            <span className="font-mono">{i.account}</span>
          </Fact>
        )}
        {Object.entries(i.config).map(([k, v]) => (
          <Fact key={k} label={help.fields?.find((f) => f.key === k)?.label ?? k}>
            <span className="font-mono text-xs break-all">{v}</span>
          </Fact>
        ))}
        {i.credential_hint && (
          <Fact label={help.short}>
            <span className="font-mono">…{i.credential_hint}</span>
          </Fact>
        )}
        <Fact label="Last successful sync">
          {i.last_success_at ? timeAgo(i.last_success_at) : "Not yet"}
        </Fact>
        <Fact label="Data through">
          {i.data_through ? formatDate(i.data_through) : "—"}
          {i.provider_refreshed_at && (
            <span className="block text-xs text-muted">
              Provider refreshed {timeAgo(i.provider_refreshed_at)}
            </span>
          )}
        </Fact>
        {seatBased && (
          <Fact label="Assigned seats">
            <span className="num">{i.seats}</span>{" "}
            <Link to="/app/adoption" className="text-xs text-accent-text hover:underline">
              See adoption
            </Link>
          </Fact>
        )}
        {help.spend && (
          <Fact label={seatBased ? "On-demand spend, 30 days" : "Spend, last 30 days"}>
            <span className="num">{formatAmount(i.spend_30d)}</span>
          </Fact>
        )}
        {i.provider === "google_workspace" && (
          <Fact label="Fills in">
            <Link to="/app/settings/directory" className="text-accent-text hover:underline">
              People and teams
            </Link>
          </Fact>
        )}
      </dl>
      {r && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-y border-line py-2.5 text-sm">
          <StatusChip
            status={r.within_tolerance ? "good" : "warning"}
            label={r.within_tolerance ? "Reconciled" : "Does not reconcile"}
          />
          <span className="text-muted">
            {formatDate(r.window_start)} – {formatDate(r.window_end)}: provider reports{" "}
            <span className="num text-fg">{formatAmount(r.provider_total)}</span>, Cairn has{" "}
            <span className="num text-fg">{formatAmount(r.cairn_total)}</span>
            {r.difference_pct !== null && <> ({r.difference_pct}% apart; tolerance 0.5%)</>}
          </span>
        </div>
      )}
      {rotating && canWrite && <RotateKey integration={i} onDone={() => setRotating(false)} />}
      <div>
        <Button
          size="sm"
          variant="ghost"
          onClick={() => setShowRuns((v) => !v)}
          aria-expanded={showRuns}
        >
          {showRuns ? "Hide sync history" : "Show sync history"}
        </Button>
        {showRuns && <Runs integrationId={i.id} />}
      </div>
    </Section>
  );
}

function RotateKey({ integration, onDone }: { integration: Integration; onDone: () => void }) {
  const qc = useQueryClient();
  const [key, setKey] = useState("");
  const rotate = useMutation({
    mutationFn: () =>
      api(`/api/v1/integrations/${integration.id}/credential`, {
        method: "PUT",
        body: { api_key: key.trim() },
      }),
    onSuccess: () => {
      setKey("");
      refreshAll(qc);
      onDone();
    },
    onError: () => setKey(""),
  });
  return (
    <form
      autoComplete="off"
      onSubmit={(e) => {
        e.preventDefault();
        rotate.mutate();
      }}
      className="flex flex-col gap-3 border border-line p-4"
    >
      <div className="grid gap-3 sm:grid-cols-[1fr_auto] sm:items-end">
        {KEY_HELP[integration.provider].keyFile ? (
          <TextInput
            label={`New ${KEY_HELP[integration.provider].label}`}
            type="file"
            accept="application/json,.json"
            required
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (!file) return setKey("");
              void file.text().then(setKey);
            }}
            hint="The new key is checked with the provider before it replaces the old one."
          />
        ) : (
          <TextInput
            label={`New ${KEY_HELP[integration.provider].label}`}
            type="password"
            required
            minLength={8}
            autoComplete="new-password"
            spellCheck={false}
            value={key}
            onChange={(e) => setKey(e.target.value)}
            hint={`The new ${KEY_HELP[integration.provider].short.toLowerCase()} is checked with the provider before it replaces the old one.`}
          />
        )}
        <Button type="submit" variant="primary" disabled={rotate.isPending || !key.trim()}>
          {rotate.isPending
            ? "Checking…"
            : `Replace ${KEY_HELP[integration.provider].short.toLowerCase()}`}
        </Button>
      </div>
      <ErrorNote error={rotate.error} />
    </form>
  );
}

const RUN_STATUS = { running: "syncing", succeeded: "healthy", failed: "failing" } as const;
const RUN_LABEL = { running: "Running", succeeded: "Succeeded", failed: "Failed" } as const;

function Runs({ integrationId }: { integrationId: string }) {
  const runs = useQuery({
    queryKey: ["integration-runs", integrationId],
    queryFn: () => api<SyncRun[]>(`/api/v1/integrations/${integrationId}/runs`),
  });
  if (runs.isPending) return <Loading />;
  if (runs.error) return <ErrorNote error={runs.error} />;
  if (!runs.data.length) return <p className="py-2 text-sm text-muted">No syncs yet.</p>;
  return (
    <Table head={["Started", "Trigger", "Result", "Window", "Rows", "Provider", "Cairn"]}>
      {runs.data.map((run) => (
        <tr key={run.id}>
          <td className={`${cell} text-xs text-muted`}>{timeAgo(run.created_at)}</td>
          <td className={cell}>{run.trigger}</td>
          <td className={cell}>
            <StatusChip status={RUN_STATUS[run.status]} label={RUN_LABEL[run.status]} />
            {run.error_message && (
              <p className="mt-1 max-w-xs text-xs text-muted">{run.error_message}</p>
            )}
          </td>
          <td className={`${cell} font-mono text-xs text-muted`}>
            {run.window_start} – {run.window_end}
          </td>
          <td className={`${cell} num text-right`}>{run.fact_rows.toLocaleString("en-US")}</td>
          <td className={`${cell} num text-right`}>
            {run.provider_total ? formatAmount(run.provider_total) : "—"}
          </td>
          <td className={`${cell} num text-right`}>
            {run.cairn_total ? formatAmount(run.cairn_total) : "—"}
          </td>
        </tr>
      ))}
    </Table>
  );
}

const KIND_LABEL: Record<EntityKind, string> = {
  project: "Project",
  workspace: "Workspace",
  api_key: "API key",
};

const PROVIDER_LABEL: Record<string, string> = {
  openai: "OpenAI",
  anthropic: "Anthropic",
  github_copilot: "GitHub Copilot",
  cursor: "Cursor",
  azure_openai: "Azure OpenAI",
  aws_bedrock: "AWS Bedrock",
  google_vertex: "Google Vertex AI",
  google_workspace: "Google Workspace",
};

function Attribution({ canWrite }: { canWrite: boolean }) {
  const qc = useQueryClient();
  const entities = useQuery({
    queryKey: ["external-entities"],
    queryFn: () => api<ExternalEntity[]>("/api/v1/external-entities"),
  });
  const rules = useQuery({
    queryKey: ["attribution-rules"],
    queryFn: () => api<AttributionRule[]>("/api/v1/attribution-rules"),
  });
  const projects = useQuery({
    queryKey: ["projects"],
    queryFn: () => api<Project[]>("/api/v1/projects"),
  });
  const map = useMutation({
    mutationFn: async ({ entity, projectId }: { entity: ExternalEntity; projectId: string }) => {
      if (projectId)
        return api("/api/v1/attribution-rules", {
          method: "POST",
          body: { entity_kind: entity.kind, entity_id: entity.id, project_id: projectId },
        });
      const rule = rules.data?.find((r) => r.match_type === "entity" && r.entity_id === entity.id);
      if (rule) await api(`/api/v1/attribution-rules/${rule.id}`, { method: "DELETE" });
      return undefined;
    },
    onSettled: () => refreshAll(qc),
  });
  const removeRule = useMutation({
    mutationFn: (id: string) => api(`/api/v1/attribution-rules/${id}`, { method: "DELETE" }),
    onSettled: () => refreshAll(qc),
  });
  const scoped = (entities.data ?? []).filter((e) => e.kind !== "api_key");
  const keys = (entities.data ?? []).filter((e) => e.kind === "api_key");
  const nameRules = (rules.data ?? []).filter((r) => r.match_type === "name_contains");
  const activeProjects = (projects.data ?? []).filter((p) => p.status === "active");

  const rows = (list: ExternalEntity[]) =>
    list.map((e) => {
      const direct = rules.data?.some((r) => r.match_type === "entity" && r.entity_id === e.id);
      return (
        <tr key={e.id}>
          <td className={cell}>
            <div className="flex flex-wrap items-center gap-2">
              {e.name}
              {e.hint && <span className="font-mono text-xs text-muted">…{e.hint}</span>}
              {!e.discovered && (
                <Chip title="Seen in usage data but not in the provider's list, for example a deleted key">
                  Not listed
                </Chip>
              )}
            </div>
            <div className="text-xs text-muted">
              {PROVIDER_LABEL[e.provider] ?? e.provider} · {KIND_LABEL[e.kind]}
            </div>
          </td>
          <td className={`${cell} num text-right`}>{formatAmount(e.spend_30d)}</td>
          <td className={cell}>
            {canWrite ? (
              <select
                aria-label={`Cairn project for ${e.name}`}
                className="h-8 w-full max-w-56 rounded-[2px] border border-line bg-surface px-2 text-sm"
                value={direct ? (e.project_id ?? "") : ""}
                disabled={map.isPending}
                onChange={(ev) => map.mutate({ entity: e, projectId: ev.target.value })}
              >
                <option value="">
                  {!direct && e.project_name ? `By rule: ${e.project_name}` : "Unattributed"}
                </option>
                {activeProjects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            ) : (
              (e.project_name ?? <span className="text-muted">Unattributed</span>)
            )}
          </td>
        </tr>
      );
    });

  return (
    <Section
      className="border-t border-line pt-6"
      title={<span className="text-lg font-normal">Attribution</span>}
    >
      <p className="text-sm text-muted">
        Map provider projects, workspaces and API keys to Cairn projects. A mapped API key wins over
        its project or workspace. Changes apply to all synced history at once.
      </p>
      <ErrorNote error={entities.error ?? rules.error ?? map.error ?? removeRule.error} />
      {canWrite && projects.isSuccess && activeProjects.length === 0 && (
        <Banner kind="info">
          Create projects under Settings → Directory first; then map spend to them here.
        </Banner>
      )}
      {entities.isPending ? (
        <Loading />
      ) : !entities.data?.length ? (
        <p className="text-sm text-muted">
          Nothing discovered yet. It appears after the first sync.
        </p>
      ) : (
        <>
          {scoped.length > 0 && (
            <Table head={["Project or workspace", "Spend, 30 days", "Cairn project"]}>
              {rows(scoped)}
            </Table>
          )}
          {keys.length > 0 && (
            <Table head={["API key", "Spend, 30 days", "Cairn project"]}>{rows(keys)}</Table>
          )}
        </>
      )}
      <h3 className="mt-2 text-sm font-medium">Name rules</h3>
      <p className="text-sm text-muted">
        Catch projects, workspaces or keys by name, including ones created later. Direct mappings
        above win over name rules.
      </p>
      {nameRules.length > 0 && (
        <Table head={["Applies to", "Name contains", "Cairn project", ""]}>
          {nameRules.map((r) => (
            <tr key={r.id}>
              <td className={cell}>{KIND_LABEL[r.entity_kind]}s</td>
              <td className={`${cell} font-mono text-xs`}>{r.pattern}</td>
              <td className={cell}>{r.project_name}</td>
              <td className={`${cell} text-right`}>
                {canWrite && (
                  <Button
                    size="sm"
                    variant="danger"
                    disabled={removeRule.isPending}
                    onClick={() => removeRule.mutate(r.id)}
                  >
                    Delete
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </Table>
      )}
      {canWrite && activeProjects.length > 0 && <NameRuleForm projects={activeProjects} />}
    </Section>
  );
}

function NameRuleForm({ projects }: { projects: Project[] }) {
  const qc = useQueryClient();
  const [kind, setKind] = useState<EntityKind>("project");
  const [pattern, setPattern] = useState("");
  const [projectId, setProjectId] = useState(projects[0]?.id ?? "");
  const create = useMutation({
    mutationFn: () =>
      api("/api/v1/attribution-rules", {
        method: "POST",
        body: { entity_kind: kind, pattern: pattern.trim(), project_id: projectId },
      }),
    onSuccess: () => {
      setPattern("");
      refreshAll(qc);
    },
  });
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        create.mutate();
      }}
      className="flex flex-col gap-3"
    >
      <div className="grid gap-3 sm:grid-cols-[160px_1fr_1fr_auto] sm:items-end">
        <Select
          label="Applies to"
          value={kind}
          onChange={(e) => setKind(e.target.value as EntityKind)}
        >
          <option value="project">Projects</option>
          <option value="workspace">Workspaces</option>
          <option value="api_key">API keys</option>
        </Select>
        <TextInput
          label="Name contains"
          required
          maxLength={200}
          value={pattern}
          onChange={(e) => setPattern(e.target.value)}
          placeholder="support"
        />
        <Select
          label="Cairn project"
          value={projectId}
          onChange={(e) => setProjectId(e.target.value)}
        >
          {projects.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </Select>
        <Button type="submit" disabled={create.isPending || !pattern.trim()}>
          Add rule
        </Button>
      </div>
      <ErrorNote error={create.error} />
    </form>
  );
}
