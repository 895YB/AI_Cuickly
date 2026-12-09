/** The global date range: one range scopes every view and lives in the URL
 *  (?range=30d, or ?from=YYYY-MM-DD&to=YYYY-MM-DD for a custom range). Dates are UTC days. */
export type Preset = "mtd" | "7d" | "30d" | "90d" | "last_month";
export type DateRange = { start: string; end: string; preset: Preset | "custom"; label: string };

export const PRESETS: { id: Preset; label: string }[] = [
  { id: "7d", label: "Last 7 days" },
  { id: "30d", label: "Last 30 days" },
  { id: "90d", label: "Last 90 days" },
  { id: "mtd", label: "Month to date" },
  { id: "last_month", label: "Last month" },
];
export const DEFAULT_PRESET: Preset = "30d";

const ISO = /^\d{4}-\d{2}-\d{2}$/;

export function todayUtc(now: Date = new Date()): string {
  return now.toISOString().slice(0, 10);
}

export function addDays(iso: string, n: number): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

function isValidIso(value: string | null): value is string {
  return (
    !!value &&
    ISO.test(value) &&
    !Number.isNaN(Date.parse(`${value}T00:00:00Z`)) &&
    new Date(`${value}T00:00:00Z`).toISOString().startsWith(value)
  );
}

const fmt = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
const fmtYear = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  year: "numeric",
  timeZone: "UTC",
});

export function formatRange(start: string, end: string): string {
  const s = new Date(`${start}T00:00:00Z`);
  const e = new Date(`${end}T00:00:00Z`);
  return s.getUTCFullYear() === e.getUTCFullYear()
    ? `${fmt.format(s)} – ${fmtYear.format(e)}`
    : `${fmtYear.format(s)} – ${fmtYear.format(e)}`;
}

export function presetRange(preset: Preset, today: string): { start: string; end: string } {
  switch (preset) {
    case "7d":
      return { start: addDays(today, -6), end: today };
    case "30d":
      return { start: addDays(today, -29), end: today };
    case "90d":
      return { start: addDays(today, -89), end: today };
    case "mtd":
      return { start: `${today.slice(0, 7)}-01`, end: today };
    case "last_month": {
      const firstThis = `${today.slice(0, 7)}-01`;
      const end = addDays(firstThis, -1);
      return { start: `${end.slice(0, 7)}-01`, end };
    }
  }
}

export function resolveRange(params: URLSearchParams, today: string = todayUtc()): DateRange {
  const from = params.get("from");
  const to = params.get("to");
  if (isValidIso(from) && isValidIso(to) && from <= to && to <= today) {
    return { start: from, end: to, preset: "custom", label: formatRange(from, to) };
  }
  const raw = params.get("range");
  const preset = (PRESETS.find((p) => p.id === raw)?.id ?? DEFAULT_PRESET) as Preset;
  const { start, end } = presetRange(preset, today);
  return { start, end, preset, label: PRESETS.find((p) => p.id === preset)?.label ?? preset };
}

/** Writes a range into URL params, keeping every other param. */
export function withRange(
  params: URLSearchParams,
  next: { preset: Preset } | { start: string; end: string },
): URLSearchParams {
  const out = new URLSearchParams(params);
  out.delete("range");
  out.delete("from");
  out.delete("to");
  if ("preset" in next) {
    if (next.preset !== DEFAULT_PRESET) out.set("range", next.preset);
  } else {
    out.set("from", next.start);
    out.set("to", next.end);
  }
  return out;
}

/** Only the range params, for carrying the range across navigation. */
export function rangeSearch(params: URLSearchParams): string {
  const out = new URLSearchParams();
  for (const key of ["range", "from", "to"]) {
    const v = params.get(key);
    if (v) out.set(key, v);
  }
  const s = out.toString();
  return s ? `?${s}` : "";
}
