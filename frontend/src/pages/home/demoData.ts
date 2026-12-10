/** Illustrative demo figures for the marketing page. Invented; every place that shows them
 *  says so. Effects in each explanation sum exactly to (current − previous); a test checks it. */
import type { StackPoint, WaterfallStep } from "../../charts/index.ts";

export const LEDGER_LINES: { source: string; amount: string }[] = [
  { source: "OpenAI · GPT-6.2 Sol · Support Assistant", amount: "3010.00" },
  { source: "Anthropic · Claude Fable 5.2 · Code Review Bot", amount: "2284.40" },
  { source: "OpenAI · GPT-6 Luna · Search Rerank", amount: "1180.75" },
  { source: "Google · Gemini 4 Carbon · Search Rerank", amount: "942.10" },
  { source: "Anthropic · Claude Haiku 5.5 · Docs Summarizer", amount: "731.55" },
  { source: "GitHub Copilot · 120 seats · Engineering", amount: "2280.00" },
  { source: "OpenAI · GPT-6.2 Sol · Internal Chat", amount: "618.20" },
];

export type DemoMonth = {
  id: string;
  label: string;
  previousLabel: string;
  previous: string;
  volume: string;
  mix: string;
  price: string;
  new: string;
  current: string;
  sentence: string;
};

const NOVEMBER: DemoMonth = {
  id: "nov",
  label: "November",
  previousLabel: "October",
  previous: "11202.50",
  volume: "2989.00",
  mix: "462.00",
  price: "0.00",
  new: "759.00",
  current: "15412.50",
  sentence:
    "Spend rose $4,210.00 (37.6%) from October. The largest driver was token volume (+$2,989.00), plus a newly adopted model (+$759.00).",
};

export const DEMO_MONTHS: DemoMonth[] = [
  {
    id: "sep",
    label: "September",
    previousLabel: "August",
    previous: "9840.00",
    volume: "1215.30",
    mix: "-212.80",
    price: "0.00",
    new: "0.00",
    current: "10842.50",
    sentence:
      "Spend rose $1,002.50 (10.2%) from August. The largest driver was token volume (+$1,215.30).",
  },
  {
    id: "oct",
    label: "October",
    previousLabel: "September",
    previous: "10842.50",
    volume: "640.20",
    mix: "-121.45",
    price: "-158.75",
    new: "0.00",
    current: "11202.50",
    sentence:
      "Spend rose $360.00 (3.3%) from September. Volume grew, but a price cut and cheaper models absorbed most of it.",
  },
  NOVEMBER,
];

/** The month shown by default (November). */
export const LATEST_MONTH: DemoMonth = NOVEMBER;

export function monthSteps(m: DemoMonth): WaterfallStep[] {
  return [
    { label: m.previousLabel, amount: m.previous, kind: "total" },
    {
      label: "Volume",
      amount: m.volume,
      kind: "effect",
      note: "More or fewer tokens at the previous average price",
    },
    {
      label: "Mix",
      amount: m.mix,
      kind: "effect",
      note: "The same tokens spread differently across models",
    },
    {
      label: "Price",
      amount: m.price,
      kind: "effect",
      note: "Price per token changed for the same models",
    },
    {
      label: "New models",
      amount: m.new,
      kind: "effect",
      note: "Models with no spend the month before",
    },
    { label: m.label, amount: m.current, kind: "total" },
  ];
}

/** Fourteen days of spend by provider, for the Cost chapter. */
export const COST_DAYS: StackPoint[] = Array.from({ length: 14 }, (_, i) => {
  const day = String(i + 3).padStart(2, "0");
  const weekend = i % 7 === 5 || i % 7 === 6;
  const k = (weekend ? 0.6 : 1) * (1 + i * 0.02);
  const cents = (base: number) => (Math.round(base * k * 100) / 100).toFixed(2);
  return {
    date: `2026-11-${day}`,
    values: {
      OpenAI: cents(212 + ((i * 37) % 40)),
      Anthropic: cents(168 + ((i * 53) % 35)),
      Google: cents(64 + ((i * 29) % 18)),
    },
  };
});
