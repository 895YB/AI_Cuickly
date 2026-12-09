import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { ChartFrame, StackedColumns, Waterfall, niceScale, usdTickFormatter } from "./index.ts";

const series = [
  { key: "a", label: "OpenAI", color: "red" },
  { key: "b", label: "Anthropic", color: "blue" },
];
const data = [
  { date: "2026-12-01", values: { a: "10.10", b: "5.00" } },
  { date: "2026-12-02", values: { a: "20.00", b: "0.20" } },
];

describe("scales", () => {
  it("picks nice axis maxima and steps", () => {
    expect(niceScale(1830)).toMatchObject({ max: 2000, step: 500 });
    expect(niceScale(42)).toMatchObject({ max: 60, step: 20 });
    expect(niceScale(0).ticks).toEqual([0, 1]);
  });
  it("formats ticks in full under 10,000 and compact above", () => {
    expect(usdTickFormatter(2000)(1500)).toBe("$1,500");
    expect(usdTickFormatter(20_000)(15_000)).toBe("$15K");
    expect(usdTickFormatter(20_000)(12_500)).toBe("$12.5K");
  });
});

describe("StackedColumns", () => {
  it("reads each day by keyboard, with every series and an exact total", async () => {
    render(<StackedColumns data={data} series={series} label="Spend" />);
    const chart = screen.getByRole("group", { name: /Spend/ });
    chart.focus();
    // Focus lands on the latest day.
    expect(await screen.findByText("Total")).toBeInTheDocument();
    expect(screen.getByText("$20.20")).toBeInTheDocument();
    fireEvent.keyDown(chart, { key: "ArrowLeft" });
    expect(screen.getByText("$15.10")).toBeInTheDocument();
    expect(screen.getByText(/Tue, Dec 1, 2026: total \$15.10/)).toBeInTheDocument();
  });
});

describe("Waterfall", () => {
  it("labels each step with its signed value", () => {
    render(
      <Waterfall
        label="Change"
        steps={[
          { label: "Before", amount: "100.00", kind: "total" },
          { label: "Volume", amount: "25.00", kind: "effect" },
          { label: "Price", amount: "-5.00", kind: "effect" },
          { label: "After", amount: "120.00", kind: "total" },
        ]}
      />,
    );
    expect(screen.getByRole("img", { name: "Volume: +$25.00" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Price: −$5.00" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "After: $120.00" })).toBeInTheDocument();
  });
});

describe("ChartFrame", () => {
  it("offers a table twin and a screen-reader summary", async () => {
    render(
      <ChartFrame
        title="Daily spend"
        summary="Two days of spend."
        legend={[
          { label: "OpenAI", color: "red" },
          { label: "Anthropic", color: "blue" },
        ]}
        table={{ columns: ["Date", "Total"], rows: [["Dec 1", "$15.10"]], numeric: [false, true] }}
      >
        <div>chart body</div>
      </ChartFrame>,
    );
    expect(screen.getByText("Two days of spend.")).toHaveClass("sr-only");
    expect(screen.getByRole("list", { name: "Legend" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "View as table" }));
    expect(screen.getByRole("table", { name: "Daily spend" })).toBeInTheDocument();
    expect(screen.queryByText("chart body")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "View as chart" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("shows no legend box for a single series", () => {
    render(
      <ChartFrame
        title="One"
        summary="s"
        legend={[{ label: "Only", color: "red" }]}
        table={{ columns: [], rows: [] }}
      >
        <div />
      </ChartFrame>,
    );
    expect(screen.queryByRole("list", { name: "Legend" })).not.toBeInTheDocument();
  });
});
