import { describe, expect, it } from "vitest";
import {
  centsToAmount,
  formatAmount,
  formatPercent,
  formatUsd,
  formatWholeDollars,
  percentChange,
  sumCents,
  toCents,
} from "./money.ts";

describe("formatUsd", () => {
  it("formats decimal strings as USD", () => {
    expect(formatUsd({ amount: "61420.12345678", currency: "USD" })).toBe("$61,420.12");
    expect(formatUsd({ amount: "-4.5", currency: "USD" })).toBe("−$4.50");
  });

  it("supports compact notation for charts", () => {
    expect(formatUsd({ amount: "61420.12", currency: "USD" }, { compact: true })).toBe("$61.4K");
  });

  it("rejects non-USD and malformed amounts", () => {
    expect(() => formatUsd({ amount: "1", currency: "INR" as "USD" })).toThrow();
    expect(() => formatUsd({ amount: "1e3", currency: "USD" })).toThrow();
  });
});

describe("exact cents arithmetic", () => {
  it("parses decimal strings exactly, rounding half to even", () => {
    expect(toCents("0.1")).toBe(10n);
    expect(toCents("1234.56")).toBe(123456n);
    expect(toCents("1.005")).toBe(100n); // half to even: 100.5 → 100
    expect(toCents("1.015")).toBe(102n); // 101.5 → 102
    expect(toCents("1.00500001")).toBe(101n);
    expect(toCents("-2.499")).toBe(-250n);
    expect(() => toCents("1e3")).toThrow();
  });

  it("sums without floating-point drift", () => {
    // 0.1 + 0.2 in floats is 0.30000000000000004.
    expect(centsToAmount(sumCents(["0.10", "0.20"]))).toBe("0.30");
    expect(centsToAmount(sumCents(Array.from({ length: 1000 }, () => "0.01")))).toBe("10.00");
  });

  it("formats signed values with a true minus sign", () => {
    expect(formatAmount("12.5", { signed: true })).toBe("+$12.50");
    expect(formatAmount("-12.5", { signed: true })).toBe("−$12.50");
    expect(formatAmount("0", { signed: true })).toBe("$0.00");
  });

  it("rounds whole dollars half to even", () => {
    expect(formatWholeDollars("61400.50")).toBe("$61,400");
    expect(formatWholeDollars("61401.50")).toBe("$61,402");
    expect(formatWholeDollars("99.49")).toBe("$99");
  });

  it("computes percentage change, or nothing without a base", () => {
    expect(percentChange(11_500n, 10_000n)).toBe(15);
    expect(percentChange(9_000n, 10_000n)).toBe(-10);
    expect(percentChange(5n, 0n)).toBeNull();
    expect(formatPercent(25.83, { signed: true })).toBe("+25.8%");
    expect(formatPercent(-3, { signed: true })).toBe("−3.0%");
    expect(formatPercent(null)).toBe("—");
  });
});
