/**
 * API client. Requests go to the same origin (Vite proxies /api in development), so the
 * HttpOnly session cookie is sent automatically. The selected organization travels in the
 * X-Org-Id header.
 */
const BASE_URL =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ?? "";
const ORG_KEY = "cairn.orgId";

export type Problem = {
  title?: string;
  detail?: string;
  status?: number;
  errors?: { loc: (string | number)[]; msg: string }[];
};

export class ApiError extends Error {
  readonly status: number;
  readonly body: unknown;
  readonly traceId: string | null;

  constructor(status: number, body: unknown) {
    const problem = (body ?? {}) as Problem & { trace_id?: string };
    super(problem.detail ?? problem.title ?? `Request failed (${status})`);
    this.name = "ApiError";
    this.status = status;
    this.body = body;
    this.traceId = problem.trace_id ?? null;
  }
}

export function getOrgId(): string | null {
  return localStorage.getItem(ORG_KEY);
}

export function setOrgId(orgId: string | null): void {
  if (orgId) localStorage.setItem(ORG_KEY, orgId);
  else localStorage.removeItem(ORG_KEY);
}

type Options = {
  method?: string;
  body?: unknown;
  form?: FormData;
  org?: boolean;
  signal?: AbortSignal;
};

export async function api<T>(path: string, options: Options = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const orgId = getOrgId();
  if (options.org !== false && orgId) headers["X-Org-Id"] = orgId;
  let body: BodyInit | undefined;
  if (options.form) body = options.form;
  else if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.body);
  }
  const response = await fetch(`${BASE_URL}${path}`, {
    method: options.method ?? "GET",
    headers,
    body,
    credentials: "same-origin",
    signal: options.signal,
  });
  if (response.status === 204) return undefined as T;
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, data);
  return data as T;
}

/** Kept for the status page: a plain GET without org context. */
export function apiGet<T>(path: string): Promise<T> {
  return api<T>(path, { org: false });
}

export type CheckResult = { status: "ok" | "fail"; latency_ms: number; detail: string | null };
export type Readiness = { status: "ready" | "not_ready"; checks: Record<string, CheckResult> };
export type Meta = { name: string; version: string; environment: string; currency: "USD" };

export type Role = "owner" | "admin" | "finance" | "team_lead" | "viewer";
export type Membership = {
  org_id: string;
  org_name: string;
  org_slug: string;
  role: Role;
  is_demo: boolean;
};
export type Me = { id: string; email: string; name: string | null; memberships: Membership[] };
export type Member = {
  id: string;
  user_id: string;
  email: string;
  name: string | null;
  role: Role;
  created_at: string;
};
export type Invitation = {
  id: string;
  email: string;
  role: Role;
  status: "pending" | "accepted" | "revoked" | "expired";
  expires_at: string;
  created_at: string;
};
export type Department = { id: string; name: string; created_at: string };
export type Team = { id: string; name: string; department_id: string | null; created_at: string };
export type Person = {
  id: string;
  email: string;
  full_name: string | null;
  title: string | null;
  team_id: string | null;
  external_id: string | null;
  status: "active" | "inactive";
  created_at: string;
};
export type Project = {
  id: string;
  name: string;
  description: string | null;
  team_id: string | null;
  status: "active" | "archived";
  created_at: string;
};
export type AuditEntry = {
  id: string;
  created_at: string;
  actor_email: string | null;
  action: string;
  target_type: string;
  target_id: string | null;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  ip: string | null;
};
export type ImportResult = {
  applied: boolean;
  summary: {
    rows: number;
    create: number;
    update: number;
    unchanged: number;
    departments_to_create: string[];
    teams_to_create: string[];
  };
  errors: { row: number; field: string; message: string }[];
  warnings: string[];
};

export const ROLE_LABELS: Record<Role, string> = {
  owner: "Owner",
  admin: "Admin",
  finance: "Finance",
  team_lead: "Team lead",
  viewer: "Viewer",
};

export type Overview = {
  evidence: "demo" | "none" | "measured";
  currency: "USD";
  start: string;
  end: string;
  previous_start: string;
  previous_end: string;
  providers: string[];
  totals: { current: string; previous: string } | null;
  daily: { date: string; by_provider: Record<string, string> }[];
  forecast: {
    month: string;
    month_to_date: string;
    projected: string;
    low: string;
    high: string;
    method: string;
    band?: ForecastBand | null;
    mape_pct?: string | null;
  } | null;
  budget: { month: string; amount: string; month_to_date: string; illustrative?: boolean } | null;
  attribution: { attributed: string; unattributed: string } | null;
  explanation: {
    previous: string;
    current: string;
    volume: string;
    mix: string;
    price: string;
    new: string;
    discontinued?: string;
    seats?: string;
    sentence: string;
  } | null;
  top_movers: { name: string; current: string; previous: string }[];
  alerts: { severity: "warning" | "serious" | "critical"; title: string; detail: string }[];
  integrations: {
    provider: string;
    status: Health;
    last_synced_at: string;
  }[];
};

export type Health = "syncing" | "healthy" | "stale" | "failing" | "paused";
export type Provider =
  | "openai"
  | "anthropic"
  | "github_copilot"
  | "cursor"
  | "azure_openai"
  | "aws_bedrock"
  | "google_vertex"
  | "google_workspace";
/** One provider Cairn can connect to. "beta": built from the provider's documentation and
 *  tested against fakes only, not yet against a real account. */
export type ProviderInfo = {
  provider: Provider;
  name: string;
  status: "available" | "beta";
  usable: boolean;
  note: string | null;
  setup: { external_id?: string; principal_arn?: string };
};

export type Reconciliation = {
  window_start: string;
  window_end: string;
  provider_total: string;
  cairn_total: string;
  difference_pct: string | null;
  within_tolerance: boolean;
};
export type Integration = {
  id: string;
  provider: Provider;
  provider_name: string;
  provider_status: "available" | "beta";
  name: string;
  config: Record<string, string>; // non-secret settings (scope, table, admin email)
  status: "active" | "paused";
  health: Health;
  credential_hint: string;
  sync_from: string;
  data_through: string | null;
  last_attempt_at: string | null;
  last_success_at: string | null;
  last_error: string | null;
  provider_refreshed_at: string | null;
  created_at: string;
  account: string | null; // GitHub organization (GitHub Copilot)
  seats: number | null; // active seats, for seat-based tools
  reconciliation: Reconciliation | null;
  spend_30d: string;
  held_out_rows: number;
};
export type SyncRun = {
  id: string;
  trigger: "initial" | "schedule" | "manual";
  status: "running" | "succeeded" | "failed";
  window_start: string;
  window_end: string;
  created_at: string;
  finished_at: string | null;
  raw_records: number;
  fact_rows: number;
  held_out_rows: number;
  provider_total: string | null;
  cairn_total: string | null;
  error_class: string | null;
  error_message: string | null;
};
export type EntityKind = "project" | "workspace" | "api_key";
export type ExternalEntity = {
  id: string;
  integration_id: string;
  provider: Provider;
  kind: EntityKind;
  external_id: string;
  name: string;
  parent_external_id: string | null;
  status: string | null;
  hint: string | null;
  discovered: boolean;
  last_seen_at: string;
  spend_30d: string;
  project_id: string | null;
  project_name: string | null;
};
export type AttributionRule = {
  id: string;
  priority: number;
  entity_kind: EntityKind;
  match_type: "entity" | "name_contains";
  entity_id: string | null;
  entity_name: string | null;
  pattern: string | null;
  project_id: string;
  project_name: string;
  created_at: string;
};
export type Inventory = {
  evidence: "measured" | "demo" | "none";
  currency: "USD";
  start: string;
  end: string;
  models: {
    provider: string;
    model: string;
    spend: string;
    input_tokens: number;
    output_tokens: number;
    cache_tokens: number;
    requests: number;
    first_seen: string;
    last_seen: string;
  }[];
  assets: {
    id: string;
    provider: string;
    integration: string;
    kind: EntityKind;
    name: string;
    external_id: string;
    hint: string | null;
    status: string | null;
    discovered: boolean;
    spend: string;
    project: string | null;
  }[];
};
export type GraphNode = {
  id: string;
  column: number;
  label: string;
  detail: string | null;
  spend: string;
};
export type AssetGraph = {
  evidence: "measured" | "demo" | "none";
  currency: "USD";
  start: string;
  end: string;
  total: string;
  nodes: GraphNode[];
  edges: { source: string; target: string; spend: string }[];
};

export type UsageRow = { name: string; users: number; activity: number };
export type IdleSeat = {
  seat_id: string;
  tool: string;
  login: string;
  person: string | null;
  department: string | null;
  plan_type: string | null;
  assigned_at: string | null;
  last_used_on: string | null;
  last_activity_editor: string | null;
  days_idle: number | null;
  pending_cancellation_date: string | null;
};
export type SeatLogin = {
  external_user_id: string;
  login: string;
  person_id: string | null;
  person: string | null;
  link_id: string | null;
  last_used_on: string | null;
};
export type Adoption = {
  evidence: "measured" | "demo" | "none";
  start: string;
  end: string;
  previous_start: string;
  previous_end: string;
  idle_days: number;
  seats: {
    total: number;
    used_in_range: number;
    idle: number;
    new_unused: number;
    pending_cancellation: number;
  } | null;
  active_users: { current: number; previous: number } | null;
  daily: { date: string; active_users: number }[];
  by_department: { department: string; seats: number; used: number; idle: number }[];
  features: UsageRow[];
  editors: UsageRow[];
  models: UsageRow[];
  api_models: { provider: string; model: string; requests: number; spend: string }[];
  idle_seats: IdleSeat[] | null;
  logins: SeatLogin[] | null;
  tools: { tool: string; name: string; health: Health; last_synced_at: string | null }[];
};

// ---------------------------------------------------------------- Cost (Phase 7)

export type ForecastBand = "backtest" | "fallback" | "none";
export type Dimension =
  | "provider"
  | "model"
  | "project"
  | "team"
  | "department"
  | "api_key"
  | "token_type"
  | "source"
  | "tool";

export type SpendForecast = {
  evidence: "estimated";
  period_start: string;
  period_end: string;
  data_through: string;
  actual: string;
  point: string;
  low: string;
  high: string;
  remaining_fixed: string;
  band: ForecastBand;
  method: string;
  backtest: { horizon_days: number; origins: number; mape_pct: string | null } | null;
};

export type BudgetState = "ok" | "warning" | "at_risk" | "over";
export type BudgetScope = "org" | "department" | "team" | "project" | "provider" | "model";
export type SpendBudget = {
  id: string;
  name: string;
  scope_type: BudgetScope;
  scope_ref: string | null;
  scope_label: string;
  period: "monthly" | "quarterly";
  amount: string;
  thresholds: number[];
  alert_on_forecast: boolean;
  /** Invented demo-workspace budget: shown read-only. */
  demo?: boolean;
  status: {
    period_start: string;
    period_end: string;
    actual: string;
    used_pct: string;
    forecast: SpendForecast;
    forecast_pct: string;
    state: BudgetState;
    crossed: number[];
  };
};

export type SpendSummary = {
  evidence: "measured" | "demo";
  currency: "USD";
  start: string;
  end: string;
  previous_start: string;
  previous_end: string;
  total: string;
  previous: string;
  usage: string;
  subscriptions: string;
  unattributed: string;
  month_to_date: string;
  forecast: SpendForecast;
  budgets: SpendBudget[];
  open_anomalies: number;
};

export type BreakdownRow = {
  key: string | null;
  label: string;
  cost: string;
  previous: string;
  share_pct: string;
  split: Record<string, string>;
  tokens: number;
};
export type Breakdown = {
  evidence: "measured" | "demo";
  group_by: Dimension;
  start: string;
  end: string;
  previous_start: string;
  previous_end: string;
  total: string;
  rows: BreakdownRow[];
};

export type Timeseries = {
  evidence: "measured" | "demo";
  group_by: Dimension;
  interval: "day" | "week" | "month";
  series: { key: string; label: string }[];
  points: { date: string; values: Record<string, string> }[];
};

export type SpendExplanation = {
  evidence: "measured" | "demo";
  base_start: string;
  base_end: string;
  start: string;
  end: string;
  previous: string;
  current: string;
  change: string;
  effects: Record<
    "volume" | "mix" | "price" | "new" | "discontinued" | "seats_count" | "seats_price",
    string
  >;
  rounding_residual: string;
  sentence: string;
  movers: { name: string; previous: string; current: string }[];
  method: string;
};

export type AnomalyStatus = "open" | "acknowledged" | "dismissed";
export type SpendAnomaly = {
  dimension: "provider" | "model" | "project";
  key: string;
  label: string;
  day: string;
  actual: string;
  baseline: string;
  delta: string;
  z: number | null;
  direction: "spike" | "drop";
  status: AnomalyStatus;
  reason: string | null;
};
export type Anomalies = {
  evidence: "measured" | "demo";
  start: string;
  end: string;
  method: string;
  thresholds: { z: string; min_usd: string; min_pct: string };
  items: SpendAnomaly[];
};
export type SpendSettings = { anomaly_z: string; anomaly_min_usd: string; anomaly_min_pct: string };

export type AlertEvent = {
  id: string;
  kind: "budget_threshold" | "budget_forecast" | "anomaly";
  severity: "info" | "warning" | "serious" | "critical";
  title: string;
  detail: string;
  link: string | null;
  created_at: string;
  acknowledged_at: string | null;
  email_status: string;
};
export type Alerts = { open: number; items: AlertEvent[] };

export type SubscriptionTerm = { effective_from: string; unit_price: string; quantity: number };
export type Subscription = {
  id: string;
  name: string;
  vendor: string;
  plan: string | null;
  billing_period: "monthly" | "annual";
  start_date: string;
  end_date: string | null;
  renewal_date: string | null;
  department_id: string | null;
  team_id: string | null;
  project_id: string | null;
  owner_label: string | null;
  integration_id: string | null;
  synced_seats: number | null;
  notes: string | null;
  unit_price: string;
  quantity: number;
  monthly_cost: string;
  active: boolean;
  terms: SubscriptionTerm[];
  read_only?: boolean;
};
export type SubscriptionImport = {
  applied: boolean;
  created: number;
  updated: number;
  errors: { row: number; field: string; message: string }[];
  warnings: string[];
};

/** Download a file from an org-scoped endpoint (the org header rules out a plain link). */
export async function download(path: string, filename: string): Promise<void> {
  const headers: Record<string, string> = {};
  const orgId = getOrgId();
  if (orgId) headers["X-Org-Id"] = orgId;
  const response = await fetch(`${BASE_URL}${path}`, { headers, credentials: "same-origin" });
  if (!response.ok) throw new ApiError(response.status, await response.json().catch(() => null));
  const url = URL.createObjectURL(await response.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

// ---- ROI (phase 8). Measured unit costs and the estimate come from separate endpoints.
export type TokenRate = {
  key: string | null;
  label: string;
  token_cost: string;
  tokens: number;
  per_million: string | null;
};
export type SeatToolMetrics = {
  name: string;
  subscriptions: string[];
  seats: number;
  active_users: number;
  active_user_days: number;
  cost: string | null;
  per_seat: string | null;
  per_active_user: string | null;
};
export type RoiDimension = "model" | "provider" | "project" | "team" | "department" | "token_type";
export type UnitMetrics = {
  evidence: "measured" | "demo";
  currency: "USD";
  start: string;
  end: string;
  group_by: RoiDimension;
  all_usage: TokenRate;
  tokens: TokenRate[];
  tools: SeatToolMetrics[];
  method: string;
};
export type RoiAssumptions = {
  version: number | null;
  example: boolean;
  minutes_saved_per_active_day: string;
  loaded_hourly_cost_usd: string;
  note: string | null;
  created_at: string | null;
  created_by: string | null;
};
export type RoiAssumptionsHistory = { current: RoiAssumptions | null; history: RoiAssumptions[] };
export type RoiInput = { name: string; value: string; source: "measured" | "assumed" | "entered" };
export type ToolEstimate = {
  name: string;
  inputs: RoiInput[];
  hours_saved: string;
  value: string;
  cost: string | null;
  net: string | null;
  break_even_minutes: string | null;
};
export type RoiEstimate = {
  evidence: "estimated";
  data: "measured" | "demo";
  currency: "USD";
  start: string;
  end: string;
  assumptions: RoiAssumptions | null;
  formula: string;
  tools: ToolEstimate[];
  total_value: string | null;
  total_cost: string | null;
  scope: string;
};

// ---- Control (phase 9): the AI app registry, alert rules and team access.
export type AppStatus = "approved" | "under_review" | "not_approved" | "retired";
export type AppCategory =
  "coding_assistant" | "chat_assistant" | "model_api" | "agent_platform" | "other";
export type AppSource = {
  kind: "integration" | "subscription" | "provider";
  ref: string;
  label: string;
  spend: string | null;
};
export type AiApp = {
  id: string;
  name: string;
  vendor: string;
  category: AppCategory;
  status: AppStatus;
  owner_team_id: string | null;
  owner_team: string | null;
  url: string | null;
  notes: string | null;
  review_by: string | null;
  review_overdue: boolean;
  decision_note: string | null;
  decided_by: string | null;
  decided_at: string | null;
  sources: AppSource[];
  spend: string | null;
  /** Invented demo-workspace app: shown read-only. */
  demo?: boolean;
};
export type AppRegistry = {
  evidence: "measured" | "demo";
  currency: "USD";
  start: string;
  end: string;
  apps: AiApp[];
  unregistered: AppSource[];
  counts: Record<AppStatus | "unregistered", number>;
};
export type RuleRole = "owner" | "admin" | "finance" | "team_lead";
export type AlertRuleItem = {
  kind: string;
  label: string;
  description: string;
  enabled: boolean;
  email: boolean;
  roles: RuleRole[];
  allowed_roles: RuleRole[];
  customized: boolean;
};
export type TeamRef = { id: string; name: string };
export type ControlAccess = {
  roles: { role: Role; description: string; permissions: string[] }[];
  team_leads: {
    user_id: string;
    email: string;
    name: string | null;
    teams: TeamRef[];
    /** Invented demo-workspace team lead: shown read-only. */
    demo?: boolean;
  }[];
  teams: TeamRef[];
};

// ---------------------------------------------------------------- Optimization (Phase 10)

export type RecRule =
  "unused_seats" | "duplicate_tools" | "idle_keys" | "model_mix" | "budget_risk";
export type RecStatus = "open" | "accepted" | "dismissed" | "realized";
export type Confidence = "high" | "medium" | "low";
export type RecInput = { name: string; value: string; source: string };
export type Recommendation = {
  id: string;
  rule: RecRule;
  rule_label: string;
  title: string;
  kind: "savings" | "hygiene" | "risk";
  confidence: Confidence;
  est_monthly_savings: string | null;
  formula: string;
  assumptions: RecInput[];
  evidence: { label: string; detail: string }[];
  evidence_hidden: number;
  status: RecStatus;
  still_applies: boolean;
  reason: string | null;
  baseline_monthly_cost: string | null;
  current_monthly_cost: string | null;
  measured_change: string | null;
  realized_monthly_savings: string | null;
  trackable: boolean;
  decided_by: string | null;
  decided_at: string | null;
  first_seen_at: string;
};
export type Recommendations = {
  evidence: "measured" | "demo";
  window_start: string;
  window_end: string;
  totals: {
    open_savings: string;
    open_savings_low: string;
    open_count: number;
    accepted_savings: string;
    realized_savings: string;
    unpriced: number;
  };
  counts: Record<string, number>;
  items: Recommendation[];
};
export type RecAction = "accept" | "dismiss" | "mark_realized" | "reopen";
export type OptimizeSettings = {
  unused_seat_days: number;
  idle_key_days: number;
  model_mix_min_usd: string;
  model_mix_min_pct: number;
};
export type ModelPrice = {
  id: string;
  provider: string;
  provider_label: string;
  model: string;
  family: string | null;
  input_per_m: string;
  output_per_m: string;
  cache_read_per_m: string | null;
  cache_write_per_m: string | null;
  source_url: string;
  checked_on: string;
  age_days: number;
  updated_by: string | null;
  updated_at: string;
};
export type LabRow = {
  provider: string;
  provider_label: string;
  model: string;
  in_use: boolean;
  tokens: Record<string, number>;
  measured_cost: string | null;
  measured_per_m: Record<string, string>;
  catalog: ModelPrice | null;
  catalog_cost: string | null;
  catalog_gap: string | null;
};
export type ModelLab = {
  evidence: "measured" | "demo";
  window_start: string;
  window_end: string;
  rows: LabRow[];
  quality: string;
  latency: string;
};
