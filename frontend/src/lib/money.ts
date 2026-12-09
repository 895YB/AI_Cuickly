/**
 * USD formatting. The API sends amounts as decimal strings ({ amount: "123.45678900", currency: "USD" }).
 * Display rounds to cents; full-precision arithmetic arrives with a decimal library in Phase 4.
 */
export type Money = { amount: string; currency: "USD" };

const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const usdCompact = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  notation: "compact",
  maximumFractionDigits: 1,
});

export function formatUsd(money: Money, opts: { compact?: boolean } = {}): string {
  if (money.currency !== "USD") throw new Error(`Unsupported currency: ${money.currency}`);
  if (!/^-?\d+(\.\d+)?$/.test(money.amount)) throw new Error(`Invalid amount: ${money.amount}`);
  // Intl accepts decimal strings directly, avoiding a float conversion of the full value.
  const value = money.amount as unknown as number;
  return (opts.compact ? usdCompact : usd).format(value);
}
