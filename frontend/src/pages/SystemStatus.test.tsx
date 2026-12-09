import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { App } from "../App.tsx";
import { renderWithProviders } from "../test/render.tsx";

function mockFetch(responses: Record<string, { status: number; body: unknown }>) {
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const path = String(input);
    const match = responses[path];
    if (!match) throw new TypeError("Failed to fetch");
    return new Response(JSON.stringify(match.body), { status: match.status });
  });
}

const meta = {
  status: 200,
  body: { name: "cairn-api", version: "0.1.0", environment: "test", currency: "USD" },
};

describe("System status page", () => {
  it("shows Ready when every check passes", async () => {
    mockFetch({
      "/readyz": {
        status: 200,
        body: {
          status: "ready",
          checks: {
            database: { status: "ok", latency_ms: 3.2, detail: null },
            redis: { status: "ok", latency_ms: 1.1, detail: null },
          },
        },
      },
      "/api/v1/meta": meta,
    });
    renderWithProviders(<App />, { route: "/status" });
    expect(await screen.findByText("● Ready")).toBeInTheDocument();
    expect(screen.getByText("database")).toBeInTheDocument();
    expect(await screen.findByText(/currency USD/)).toBeInTheDocument();
  });

  it("shows per-check detail when the API answers 503", async () => {
    mockFetch({
      "/readyz": {
        status: 503,
        body: {
          status: "not_ready",
          checks: { redis: { status: "fail", latency_ms: 2000, detail: "timed out after 2.0s" } },
        },
      },
      "/api/v1/meta": meta,
    });
    renderWithProviders(<App />, { route: "/status" });
    expect(await screen.findByText("◐ Not ready")).toBeInTheDocument();
    expect(screen.getByText("timed out after 2.0s")).toBeInTheDocument();
  });

  it("shows an error when the API is unreachable", async () => {
    mockFetch({});
    renderWithProviders(<App />, { route: "/status" });
    expect(await screen.findByRole("alert")).toHaveTextContent("API unreachable");
  });
});

describe("Routing", () => {
  it("renders the home page and a 404 page", async () => {
    renderWithProviders(<App />, { route: "/" });
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Know what every AI dollar buys.",
    );
  });

  it("renders not found for unknown routes", async () => {
    renderWithProviders(<App />, { route: "/nope" });
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("Page not found");
  });
});
