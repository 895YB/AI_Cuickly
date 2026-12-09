/**
 * USD only. The API sends amounts as decimal strings. Arithmetic on money happens in integer
 * cents (BigInt), never in floating point; numbers are only used for chart geometry.
 */
export type Money = { amount: string; currency: "USD" };

const DECIMAL = /^(-?)(\d+)(?:\.(\d+))?$/;

const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const usdCompact = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  notation: "compact",
  maximumFractionDigits: 1,
});

export function formatUsd(money: Money, opts: { compact?: boolean } = {}): string {
  if (money.currency !== "USD") throw new Error(`Unsupported currency: ${money.currency}`);
  return formatAmount(money.amount, opts);
}

/** Exact parse of a decimal string to cents, rounding half-to-even past two places. */
export function toCents(amount: string): bigint {
  const m = DECIMAL.exec(amount.trim());
  if (!m) throw new Error(`Invalid amount: ${amount}`);
  const [, sign, whole, frac = ""] = m;
  let cents = BigInt(whole ?? "0") * 100n + BigInt((frac + "00").slice(0, 2));
  const rest = frac.slice(2);
  if (rest && /[1-9]/.test(rest)) {
    const first = Number(rest.charAt(0));
    const tail = /[1-9]/.test(rest.slice(1));
    if (first > 5 || (first === 5 && (tail || cents % 2n === 1n))) cents += 1n;
  }
  return sign ? -cents : cents;
}

export function centsToAmount(cents: bigint): string {
  const neg = cents < 0n;
  const abs = neg ? -cents : cents;
  const whole = abs / 100n;
  const frac = (abs % 100n).toString().padStart(2, "0");
  return `${neg ? "-" : ""}${whole}.${frac}`;
}

/** Format a decimal string. Intl accepts decimal strings, so no float conversion happens. */
export function formatAmount(
  amount: string,
  opts: { compact?: boolean; signed?: boolean } = {},
): string {
  const normalized = centsToAmount(toCents(amount));
  const formatter = opts.compact ? usdCompact : usd;
  const text = formatter.format(normalized as unknown as number);
  if (opts.signed && !normalized.startsWith("-") && toCents(normalized) !== 0n) return `+${text}`;
  return text.replace(/^-/, "−");
}

export function formatCents(
  cents: bigint,
  opts: { compact?: boolean; signed?: boolean } = {},
): string {
  return formatAmount(centsToAmount(cents), opts);
}

export function sumCents(amounts: string[]): bigint {
  return amounts.reduce((acc, a) => acc + toCents(a), 0n);
}

/** Percentage change, one decimal. Returns null when there is no base to compare with. */
export function percentChange(current: bigint, previous: bigint): number | null {
  if (previous === 0n) return null;
  // Scaled integer division keeps this exact to 0.1%.
  const scaled = ((current - previous) * 10000n) / (previous < 0n ? -previous : previous);
  return Number(scaled) / 100;
}

export function formatPercent(value: number | null, opts: { signed?: boolean } = {}): string {
  if (value === null) return "—";
  const text = `${Math.abs(value).toFixed(1)}%`;
  if (!opts.signed || value === 0) return text;
  return value > 0 ? `+${text}` : `−${text}`;
}

/** For chart geometry only. */
export function toNumber(amount: string): number {
  return Number(amount);
}

/** Whole dollars, rounded half-to-even: for figures where cents are noise (forecasts). */
export function formatWholeDollars(amount: string): string {
  const cents = toCents(amount);
  const neg = cents < 0n;
  const abs = neg ? -cents : cents;
  let dollars = abs / 100n;
  const rest = abs % 100n;
  if (rest > 50n || (rest === 50n && dollars % 2n === 1n)) dollars += 1n;
  return formatAmount(`${neg ? "-" : ""}${dollars}`).replace(/\.00$/, "");
}
