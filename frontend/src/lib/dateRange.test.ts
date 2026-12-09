import { describe, expect, it } from "vitest";
import { addDays, presetRange, rangeSearch, resolveRange, withRange } from "./dateRange.ts";

const TODAY = "2026-12-09";
const params = (s: string) => new URLSearchParams(s);

describe("global date range", () => {
  it("defaults to the last 30 days, inclusive", () => {
    expect(resolveRange(params(""), TODAY)).toMatchObject({
      start: "2026-11-10",
      end: TODAY,
      preset: "30d",
    });
  });

  it("resolves every preset", () => {
    expect(presetRange("7d", TODAY)).toEqual({ start: "2026-12-03", end: TODAY });
    expect(presetRange("mtd", TODAY)).toEqual({ start: "2026-12-01", end: TODAY });
    expect(presetRange("last_month", TODAY)).toEqual({ start: "2026-11-01", end: "2026-11-30" });
    expect(presetRange("last_month", "2027-01-15")).toEqual({
      start: "2026-12-01",
      end: "2026-12-31",
    });
    expect(presetRange("last_month", "2028-03-02")).toEqual({
      start: "2028-02-01",
      end: "2028-02-29",
    });
  });

  it("accepts a valid custom range and labels it", () => {
    const r = resolveRange(params("from=2026-11-01&to=2026-11-15"), TODAY);
    expect(r).toMatchObject({ start: "2026-11-01", end: "2026-11-15", preset: "custom" });
    expect(r.label).toBe("Nov 1 – Nov 15, 2026");
  });

  it("ignores invalid or future custom ranges", () => {
    for (const q of [
      "from=2026-11-15&to=2026-11-01",
      "from=2026-02-30&to=2026-03-01",
      "from=2026-12-01&to=2027-01-01",
      "from=x&to=y",
    ]) {
      expect(resolveRange(params(q), TODAY).preset).toBe("30d");
    }
  });

  it("writes ranges into the URL without touching other params", () => {
    const next = withRange(params("tab=people&range=7d"), {
      start: "2026-11-01",
      end: "2026-11-02",
    });
    expect(next.get("tab")).toBe("people");
    expect(next.get("range")).toBeNull();
    expect(next.get("from")).toBe("2026-11-01");
    expect(withRange(params("from=a&to=b"), { preset: "30d" }).toString()).toBe("");
    expect(rangeSearch(params("tab=x&range=90d"))).toBe("?range=90d");
  });

  it("adds days across month and year boundaries", () => {
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(addDays("2026-03-01", -1)).toBe("2026-02-28");
  });
});
