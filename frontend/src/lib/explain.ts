import type { WaterfallStep } from "../charts/index.ts";
import { toCents } from "./money.ts";

export type Effects = {
  volume: string;
  mix: string;
  price: string;
  new: string;
  discontinued?: string;
  seats?: string;
  seats_count?: string;
  seats_price?: string;
};

const NOTES: [keyof Effects, string, string][] = [
  ["volume", "Volume", "More or fewer tokens at the previous average price"],
  ["mix", "Mix", "The same tokens spread differently across models"],
  ["price", "Price", "Price per token changed for the same models"],
  ["new", "New models", "Models with no spend in the previous period"],
  ["discontinued", "Stopped", "Models and items that had spend before and none now"],
  ["seats", "Seats", "Subscription seat count and price changes"],
  ["seats_count", "Seat count", "Subscription seats added or removed"],
  ["seats_price", "Seat price", "Subscription price per seat changed"],
];
const ALWAYS = new Set<keyof Effects>(["volume", "mix", "price", "new"]);

/** Waterfall steps for a change explanation. The optional buckets appear only when they
 *  moved, so the chart stays short; every bucket is still in the table view. */
export function explanationSteps(
  previous: { amount: string; note: string },
  current: { amount: string; note: string },
  effects: Effects,
): WaterfallStep[] {
  const steps: WaterfallStep[] = [
    { label: "Previous", amount: previous.amount, kind: "total", note: previous.note },
  ];
  for (const [key, label, note] of NOTES) {
    const amount = effects[key];
    if (amount === undefined) continue;
    if (!ALWAYS.has(key) && toCents(amount) === 0n) continue;
    steps.push({ label, amount, kind: "effect", note });
  }
  steps.push({ label: "Current", amount: current.amount, kind: "total", note: current.note });
  return steps;
}
