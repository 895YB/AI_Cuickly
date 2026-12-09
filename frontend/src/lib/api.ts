/**
 * Minimal API client. In development, requests go to the same origin and Vite proxies them
 * to the backend; in other environments VITE_API_BASE_URL points at the API.
 */
const BASE_URL =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ?? "";

export class ApiError extends Error {
  readonly status: number;
  readonly body: unknown;

  constructor(status: number, body: unknown) {
    super(`API request failed with status ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.body = body;
  }
}

export async function apiGet<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE_URL}${path}`, {
    ...init,
    headers: { Accept: "application/json", ...init?.headers },
  });
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, body);
  return body as T;
}

export type CheckResult = { status: "ok" | "fail"; latency_ms: number; detail: string | null };
export type Readiness = { status: "ready" | "not_ready"; checks: Record<string, CheckResult> };
export type Meta = { name: string; version: string; environment: string; currency: "USD" };
