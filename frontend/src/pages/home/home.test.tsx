import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderToString } from "react-dom/server";
import { StaticRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { sumCents, toCents } from "../../lib/money.ts";
import { mockApi } from "../../test/mockApi.ts";
import { Home } from "../Home.tsx";
import { BookDemo } from "./BookDemo.tsx";
import { COST_DAYS, DEMO_MONTHS, LEDGER_LINES } from "./demoData.ts";

describe("homepage demo data", () => {
  it.each(DEMO_MONTHS.map((m) => [m.label, m] as const))(
    "%s: the four effects add up to the change, to the cent",
    (_, m) => {
      const effects = sumCents([m.volume, m.mix, m.price, m.new]);
      expect(toCents(m.previous) + effects).toBe(toCents(m.current));
    },
  );

  it("chains months: each month starts where the previous one ended", () => {
    for (let i = 1; i < DEMO_MONTHS.length; i++) {
      expect(DEMO_MONTHS[i]?.previous).toBe(DEMO_MONTHS[i - 1]?.current);
    }
  });

  it("has only positive ledger lines and daily values", () => {
    for (const l of LEDGER_LINES) expect(toCents(l.amount) > 0n).toBe(true);
    for (const d of COST_DAYS)
      for (const v of Object.values(d.values)) expect(toCents(v) > 0n).toBe(true);
  });
});

describe("homepage", () => {
  it("renders on the server with one h1, the demo label and no INR", () => {
    const html = renderToString(
      <StaticRouter location="/">
        <Home />
      </StaticRouter>,
    );
    expect(html.match(/<h1[\s>]/g)).toHaveLength(1);
    expect(html).toContain("DEMO");
    expect(html).not.toMatch(/₹|INR|lakh|crore/i);
    // Only connectors validated on a real account are claimed as available. None is yet:
    // OpenAI and Anthropic reconciled only $0 of spend. Everything is Beta or Planned.
    expect(html).not.toMatch(/>Available</);
    expect(html).toMatch(/>OpenAI(?:<\/span>)*<span[^>]*>Beta</);
    expect(html).toMatch(/>Anthropic(?:<\/span>)*<span[^>]*>Beta</);
    expect(html).toMatch(/>Cursor(?:<\/span>)*<span[^>]*>Beta</);
  });

  it("explains a different month when chosen", async () => {
    render(
      <StaticRouter location="/">
        <Home />
      </StaticRouter>,
    );
    const group = screen.getByRole("group", { name: "Choose a demo month" });
    await userEvent.click(within(group).getByRole("button", { name: "October" }));
    expect(within(group).getByRole("button", { name: "October" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(
      screen.getAllByText(/Spend rose \$360\.00 \(3\.3%\) from September/).length,
    ).toBeGreaterThan(0);
  });
});

describe("Book a demo", () => {
  const fill = async () => {
    await userEvent.type(screen.getByLabelText("Name"), "Ada Lovelace");
    await userEvent.type(screen.getByLabelText("Work email"), "ada@example.com");
    await userEvent.type(screen.getByLabelText("Company"), "Analytical Engines");
    await userEvent.type(screen.getByLabelText("Role"), "CTO");
    await userEvent.selectOptions(screen.getByLabelText("Monthly AI spend (USD)"), "10k_50k");
  };

  it("validates inline and sends nothing when invalid", async () => {
    const calls = mockApi({});
    render(<BookDemo />);
    await userEvent.type(screen.getByLabelText("Work email"), "not-an-email");
    await userEvent.tab();
    expect(screen.getByText(/Enter a work email address/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Book a demo" }));
    expect(screen.getByText("Enter your name.")).toBeInTheDocument();
    expect(screen.getByLabelText("Name")).toHaveAttribute("aria-invalid", "true");
    expect(calls).toHaveLength(0);
  });

  it("posts the request and confirms it", async () => {
    const calls = mockApi({
      "POST /api/v1/demo-requests": { status: 202, body: { status: "received" } },
    });
    render(<BookDemo />);
    await fill();
    await userEvent.click(screen.getByRole("button", { name: "Book a demo" }));
    expect(await screen.findByText("Thanks, Ada.")).toBeInTheDocument();
    expect(calls[0]?.body).toMatchObject({
      name: "Ada Lovelace",
      email: "ada@example.com",
      monthly_ai_spend: "10k_50k",
      website: "",
    });
  });

  it("explains rate limiting in plain language", async () => {
    mockApi({
      "POST /api/v1/demo-requests": { status: 429, body: { title: "Too many requests" } },
    });
    render(<BookDemo />);
    await fill();
    await userEvent.click(screen.getByRole("button", { name: "Book a demo" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/try again in an hour/);
  });
});
