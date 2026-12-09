/** Categorical slots in fixed order; never cycled. More than six series fold into "Other". */
export const SERIES_COLORS: readonly string[] = [
  "var(--c-series-1)",
  "var(--c-series-2)",
  "var(--c-series-3)",
  "var(--c-series-4)",
  "var(--c-series-5)",
  "var(--c-series-6)",
];

/** Color for categorical slot i (0-based). */
export function seriesColor(i: number): string {
  return SERIES_COLORS[Math.min(i, SERIES_COLORS.length - 1)] ?? "var(--c-series-1)";
}

/** Waterfall: neutral totals; a warm/cool pair for increases and decreases. */
export const WATERFALL_COLORS = {
  total: "var(--c-muted)",
  increase: "var(--c-series-2)",
  decrease: "var(--c-series-1)",
};
