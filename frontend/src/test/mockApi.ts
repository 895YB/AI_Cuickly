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
    const route = routes[key];
    if (!route) throw new Error(`Unmocked request: ${key}`);
    const result = typeof route === "function" ? route(init) : route;
    if (result.status === 204) return new Response(null, { status: 204 });
    return new Response(JSON.stringify(result.body ?? null), { status: result.status });
  });
  return calls;
}

export const ME_OWNER = {
  id: "u1",
  email: "owner@example.com",
  name: "Olive Owner",
  memberships: [{ org_id: "org-a", org_name: "Acme", org_slug: "acme-1", role: "owner" }],
};

export function meWithRole(role: string) {
  return { ...ME_OWNER, memberships: [{ ...ME_OWNER.memberships[0], role }] };
}
