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
  } | null;
  budget: { month: string; amount: string; month_to_date: string } | null;
  attribution: { attributed: string; unattributed: string } | null;
  explanation: {
    previous: string;
    current: string;
    volume: string;
    mix: string;
    price: string;
    new: string;
    sentence: string;
  } | null;
  top_movers: { name: string; current: string; previous: string }[];
  alerts: { severity: "warning" | "serious" | "critical"; title: string; detail: string }[];
  integrations: {
    provider: string;
    status: "healthy" | "stale" | "failing";
    last_synced_at: string;
  }[];
};
