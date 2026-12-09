import { describe, expect, it } from "vitest";
import { formatUsd } from "./money.ts";

describe("formatUsd", () => {
  it("formats decimal strings as USD", () => {
    expect(formatUsd({ amount: "61420.12345678", currency: "USD" })).toBe("$61,420.12");
    expect(formatUsd({ amount: "-4.5", currency: "USD" })).toBe("-$4.50");
  });

  it("supports compact notation for charts", () => {
    expect(formatUsd({ amount: "61420.12", currency: "USD" }, { compact: true })).toBe("$61.4K");
  });

  it("rejects non-USD and malformed amounts", () => {
    expect(() => formatUsd({ amount: "1", currency: "INR" as "USD" })).toThrow();
    expect(() => formatUsd({ amount: "1e3", currency: "USD" })).toThrow();
  });
});
