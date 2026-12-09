import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { App } from "../../App.tsx";
import {
  DEMO_OVERVIEW,
  ME_DEMO,
  ME_OWNER,
  NO_DATA,
  meWithRole,
  mockApi,
} from "../../test/mockApi.ts";
import { renderWithProviders } from "../../test/render.tsx";

describe("Overview", () => {
  it("labels every figure in a demo workspace and shows the exact numbers", async () => {
    const calls = mockApi({
      "GET /api/v1/me": { status: 200, body: ME_DEMO },
      "GET /api/v1/overview": { status: 200, body: DEMO_OVERVIEW },
    });
    renderWithProviders(<App />, { route: "/app/overview?range=7d" });
    expect((await screen.findAllByText("$1,200.00")).length).toBeGreaterThan(0);
    expect(screen.getByText(/DEMO DATA/)).toBeInTheDocument();
    expect(screen.getAllByText("DEMO").length).toBeGreaterThanOrEqual(6);
    expect(screen.getByText("+20.0%")).toBeInTheDocument();
    expect(screen.getByText("$61,400")).toBeInTheDocument(); // half-to-even whole dollars
    expect(screen.getByText("EST")).toBeInTheDocument();
    expect(screen.getByText("71% used")).toBeInTheDocument();
    expect(screen.getByText("92.0%")).toBeInTheDocument();
    expect(screen.getByRole("meter", { name: /71% of the monthly budget/ })).toBeInTheDocument();
    expect(screen.getAllByText(DEMO_OVERVIEW.explanation.sentence).length).toBeGreaterThan(0);
    expect(screen.getByRole("img", { name: /^Volume: \+\$150.00/ })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /^New models: \+\$100.00/ })).toBeInTheDocument();
    const movers = screen.getByRole("table", { name: /largest change/ });
    expect(within(movers).getByText("+$200.00")).toBeInTheDocument();
    // The range from the URL reaches the API.
    const overviewCall = calls.find((c) => c.path.startsWith("/api/v1/overview"));
    expect(overviewCall?.path).toMatch(/start=\d{4}-\d{2}-\d{2}&end=\d{4}-\d{2}-\d{2}/);
    expect(overviewCall?.headers["X-Org-Id"]).toBe("org-d");
  });

  it("never invents numbers for a real organization", async () => {
    let created = false;
    const calls = mockApi({
      "GET /api/v1/me": () => ({ status: 200, body: created ? ME_DEMO : ME_OWNER }),
      "GET /api/v1/overview": () => ({ status: 200, body: created ? DEMO_OVERVIEW : NO_DATA }),
      "POST /api/v1/orgs/demo": () => {
        created = true;
        return { status: 201, body: { id: "org-d", is_demo: true } };
      },
    });
    renderWithProviders(<App />, { route: "/app/overview" });
    expect(await screen.findByText("No spend data yet")).toBeInTheDocument();
    expect(screen.queryByText(/\$\d/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Explore the demo workspace" }));
    expect((await screen.findAllByText("$1,200.00")).length).toBeGreaterThan(0);
    expect(calls.some((c) => c.method === "POST" && c.path === "/api/v1/orgs/demo")).toBe(true);
  });

  it("shows a plain-language error with its trace ID and a retry", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/overview": {
        status: 500,
        body: { title: "Server error", detail: "Something broke on our side.", trace_id: "abc123" },
      },
    });
    renderWithProviders(<App />, { route: "/app/overview" });
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Something broke on our side.");
    expect(alert).toHaveTextContent("Trace abc123");
    expect(within(alert).getByRole("button", { name: /Retry/ })).toBeInTheDocument();
  });
});

describe("App shell", () => {
  it("keeps the date range in the URL when navigating", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/overview": { status: 200, body: NO_DATA },
    });
    renderWithProviders(<App />, { route: "/app/overview?range=90d" });
    const nav = await screen.findByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: /Cost/ })).toHaveAttribute(
      "href",
      "/app/cost?range=90d",
    );
    expect(screen.getByRole("button", { name: /Date range: Last 90 days/ })).toBeInTheDocument();
  });

  it("changes the range from the picker", async () => {
    const calls = mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/overview": { status: 200, body: NO_DATA },
    });
    renderWithProviders(<App />, { route: "/app/overview" });
    await userEvent.click(await screen.findByRole("button", { name: /Date range: Last 30 days/ }));
    await userEvent.click(screen.getByRole("button", { name: "Last 7 days" }));
    expect(
      await screen.findByRole("button", { name: /Date range: Last 7 days/ }),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(calls.filter((c) => c.path.startsWith("/api/v1/overview")).length).toBe(2),
    );
  });

  it("shows honest placeholders for workspaces that are not built", async () => {
    mockApi({ "GET /api/v1/me": { status: 200, body: ME_OWNER } });
    renderWithProviders(<App />, { route: "/app/optimization" });
    expect(await screen.findByText("Optimization is not built yet")).toBeInTheDocument();
    expect(screen.getByText(/phase 10/)).toBeInTheDocument();
  });

  it("switches to the paper theme and remembers it", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/overview": { status: 200, body: NO_DATA },
    });
    const { container } = renderWithProviders(<App />, { route: "/app/overview" });
    await userEvent.click(await screen.findByRole("button", { name: "Account menu" }));
    await userEvent.click(screen.getByRole("button", { name: "Paper theme" }));
    expect(container.querySelector("[data-theme='paper']")).not.toBeNull();
    expect(localStorage.getItem("cairn.theme")).toBe("paper");
  });
});

describe("Command palette", () => {
  it("opens with Ctrl+K, filters, and runs the chosen command", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: ME_OWNER },
      "GET /api/v1/overview": { status: 200, body: NO_DATA },
      "GET /api/v1/people": { status: 200, body: [] },
    });
    renderWithProviders(<App />, { route: "/app/overview" });
    await screen.findByRole("heading", { name: "Overview" });
    await userEvent.keyboard("{Control>}k{/Control}");
    const input = await screen.findByRole("combobox", { name: /Search pages/ });
    expect(input).toHaveFocus();
    await userEvent.type(input, "audit");
    expect(screen.getByRole("option", { name: /Audit log/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    await userEvent.keyboard("{Enter}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Audit log" })).toBeInTheDocument();
  });

  it("only offers what the role allows", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: meWithRole("viewer") },
      "GET /api/v1/overview": { status: 200, body: NO_DATA },
    });
    renderWithProviders(<App />, { route: "/app/overview" });
    await screen.findByRole("heading", { name: "Overview" });
    await userEvent.keyboard("{Control>}k{/Control}");
    const list = await screen.findByRole("listbox");
    expect(within(list).queryByText("Audit log")).not.toBeInTheDocument();
    expect(within(list).queryByText("Members")).not.toBeInTheDocument();
    expect(within(list).queryByText("Invite a member")).not.toBeInTheDocument();
    expect(within(list).getByText("Directory")).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});
