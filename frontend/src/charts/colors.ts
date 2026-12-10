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

/** Each provider keeps its own slot on every chart, whatever its rank or the date range:
 *  color follows the entity, never its position. Measured data names Google "Google Vertex AI",
 *  demo data "Google"; both share a slot. Providers past the six slots are neutral, and the
 *  legend and tooltip name them. */
const PROVIDER_SLOTS: Record<string, number> = {
  Anthropic: 0,
  OpenAI: 1,
  Subscriptions: 2,
  Google: 3,
  "Google Vertex AI": 3,
  "Azure OpenAI": 4,
  "AWS Bedrock": 5,
};

export function providerColor(name: string): string {
  const slot = PROVIDER_SLOTS[name];
  return slot === undefined ? "var(--c-muted)" : seriesColor(slot);
}
