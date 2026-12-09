/** Figures: stat tile, meter and sparkline. */
import { ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";
import type { ReactNode } from "react";

export function StatTile({
  label,
  value,
  chips,
  delta,
  children,
  hero = false,
}: {
  label: string;
  value: string;
  chips?: ReactNode;
  delta?: { text: string; direction: "up" | "down" | "flat"; good: boolean | null; versus: string };
  children?: ReactNode;
  hero?: boolean;
}) {
  const Arrow =
    delta?.direction === "up" ? ArrowUpRight : delta?.direction === "down" ? ArrowDownRight : Minus;
  const tone =
    delta?.good === null || delta?.good === undefined
      ? "text-muted"
      : delta.good
        ? "text-good"
        : "text-serious";
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <div className="flex items-center gap-2">
        <span className="text-[0.8125rem] text-muted">{label}</span>
        {chips}
      </div>
      {/* Proportional figures for standalone values; the same sans as everything else. */}
      <span
        className={`font-semibold tracking-[-0.02em] text-fg ${hero ? "text-5xl" : "text-[1.75rem]"} leading-none`}
      >
        {value}
      </span>
      {delta && (
        <p className="text-[0.8125rem] text-muted">
          <Arrow aria-hidden="true" className={`mr-1 inline size-4 align-[-3px] ${tone}`} />
          <span className="text-fg">{delta.text}</span> {delta.versus}
        </p>
      )}
      {children}
    </div>
  );
}

/** Budget-style meter: fill carries severity, the track is a lighter step of the same color. */
export function Meter({ ratio, label }: { ratio: number; label: string }) {
  const clamped = Math.max(0, Math.min(1, ratio));
  const color =
    ratio >= 1 ? "var(--c-critical)" : ratio >= 0.85 ? "var(--c-warning)" : "var(--c-good)";
  return (
    <div
      role="meter"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(ratio * 100)}
      className="h-2 w-full overflow-hidden rounded-full"
      style={{ background: `color-mix(in srgb, ${color} 22%, transparent)` }}
    >
      <div
        className="h-full rounded-full"
        style={{ width: `${clamped * 100}%`, background: color }}
      />
    </div>
  );
}

/** Decorative trend line; the values it shows are always available elsewhere (table view). */
export function Sparkline({
  values,
  width = 96,
  height = 24,
}: {
  values: number[];
  width?: number;
  height?: number;
}) {
  if (values.length < 2) return null;
  const max = Math.max(...values);
  const min = Math.min(...values);
  const px = (i: number) => 2 + (i / (values.length - 1)) * (width - 4);
  const py = (v: number) => height - 3 - ((v - min) / (max - min || 1)) * (height - 6);
  const d = values
    .map((v, i) => `${i ? "L" : "M"}${px(i).toFixed(1)},${py(v).toFixed(1)}`)
    .join("");
  const last = values.length - 1;
  const lastValue = values[last] ?? 0;
  return (
    <svg width={width} height={height} aria-hidden="true" className="overflow-visible">
      <path
        d={d}
        fill="none"
        stroke="var(--c-muted)"
        strokeWidth={1.5}
        strokeLinejoin="round"
        strokeLinecap="round"
      />
      <circle
        cx={px(last)}
        cy={py(lastValue)}
        r={3}
        fill="var(--c-series-1)"
        stroke="var(--c-surface)"
        strokeWidth={2}
      />
    </svg>
  );
}
