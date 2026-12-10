import { useState } from "react";
import { formatAmount, toCents } from "../lib/money.ts";
import { Tooltip } from "./ChartFrame.tsx";
import { WATERFALL_COLORS } from "./colors.ts";
import { useWidth } from "./useWidth.ts";

export type WaterfallStep = {
  label: string;
  amount: string;
  kind: "total" | "effect";
  note?: string;
};

const LABEL_W = 112;
const VALUE_W = 96;
const ROW_H = 36;
const BAR_H = 20;
const RADIUS = 4;

/** Start and end of each bar, in dollars (geometry only; amounts stay strings elsewhere). */
function runningBars(steps: WaterfallStep[]): { from: number; to: number }[] {
  const out: { from: number; to: number }[] = [];
  let running = 0;
  for (const s of steps) {
    const v = Number(s.amount);
    if (s.kind === "total") {
      running = v;
      out.push({ from: 0, to: v });
    } else {
      out.push({ from: running, to: running + v });
      running += v;
    }
  }
  return out;
}

/** Bar with the data end rounded and the start square. Grows right (dir 1) or left (dir -1). */
function barPath(x0: number, x1: number, y: number, h: number): string {
  const left = Math.min(x0, x1);
  const right = Math.max(x0, x1);
  const w = right - left;
  const r = Math.min(RADIUS, w / 2, h / 2);
  if (x1 >= x0) {
    return `M${left},${y}H${right - r}Q${right},${y} ${right},${y + r}V${y + h - r}Q${right},${y + h} ${right - r},${y + h}H${left}Z`;
  }
  return `M${right},${y}H${left + r}Q${left},${y} ${left},${y + r}V${y + h - r}Q${left},${y + h} ${left + r},${y + h}H${right}Z`;
}

/** Horizontal waterfall: previous total → effects → current total. Values at the bar ends. */
export function Waterfall({ steps, label }: { steps: WaterfallStep[]; label: string }) {
  const [ref, width] = useWidth<HTMLDivElement>(480);
  const [active, setActive] = useState<number | null>(null);
  const plotW = Math.max(80, width - LABEL_W - VALUE_W);

  const bars = runningBars(steps);
  const lo = Math.min(0, ...bars.map((b) => Math.min(b.from, b.to)));
  const hi = Math.max(0, ...bars.map((b) => Math.max(b.from, b.to)));
  const x = (v: number) => ((v - lo) / (hi - lo || 1)) * plotW;
  const height = steps.length * ROW_H;
  const activeStep = active !== null ? steps[active] : undefined;
  const activeBar = active !== null ? bars[active] : undefined;

  return (
    <div ref={ref} className="relative w-full" onPointerLeave={() => setActive(null)}>
      <svg
        width={width}
        height={height}
        role="group"
        aria-label={label}
        className="block overflow-visible"
      >
        {steps.map((s, i) => {
          const b = bars[i] ?? { from: 0, to: 0 };
          const prev = i > 0 ? bars[i - 1] : undefined;
          const top = i * ROW_H + (ROW_H - BAR_H) / 2;
          const positive = toCents(s.amount) >= 0n;
          const color =
            s.kind === "total"
              ? WATERFALL_COLORS.total
              : positive
                ? WATERFALL_COLORS.increase
                : WATERFALL_COLORS.decrease;
          const endX = LABEL_W + Math.max(x(b.from), x(b.to));
          const value = formatAmount(s.amount, { signed: s.kind === "effect" });
          const zero = b.from === b.to;
          return (
            <g
              key={s.label}
              tabIndex={0}
              role="img"
              aria-label={`${s.label}: ${value}${s.note ? `. ${s.note}` : ""}`}
              onFocus={() => setActive(i)}
              onBlur={() => setActive(null)}
              onPointerEnter={() => setActive(i)}
              className="outline-none [&:focus-visible>rect:first-child]:stroke-[var(--c-accent)]"
            >
              <rect
                x={0}
                y={i * ROW_H + 2}
                width={width}
                height={ROW_H - 4}
                rx={6}
                fill={active === i ? "var(--c-fg)" : "transparent"}
                fillOpacity={active === i ? 0.05 : 1}
                strokeWidth={2}
              />
              <text
                x={0}
                y={top + BAR_H / 2}
                dy="0.32em"
                className={`text-[0.8125rem] ${s.kind === "total" ? "fill-fg font-medium" : "fill-muted"}`}
              >
                {s.label}
              </text>
              {/* Connector from the previous bar's end: hairline, recessive. */}
              {prev && (
                <line
                  x1={LABEL_W + x(prev.to)}
                  x2={LABEL_W + x(prev.to)}
                  y1={top - (ROW_H - BAR_H)}
                  y2={top}
                  stroke="var(--c-axis)"
                  strokeWidth={1}
                />
              )}
              {!zero && (
                <path
                  d={barPath(LABEL_W + x(b.from), LABEL_W + x(b.to), top, BAR_H)}
                  fill={color}
                  opacity={active === null || active === i ? 1 : 0.5}
                  // Grows from where the step starts: left for increases and totals.
                  className={`${b.to >= b.from ? "chart-grow" : "chart-grow-reverse"} transition-opacity duration-150`}
                  style={{ animationDelay: `${i * 70}ms` }}
                />
              )}
              <text
                x={endX + 8}
                y={top + BAR_H / 2}
                dy="0.32em"
                className={`num chart-fade fill-fg text-[0.8125rem] ${s.kind === "total" ? "font-semibold" : ""}`}
                style={{ animationDelay: `${i * 70 + 250}ms` }}
              >
                {value}
              </text>
            </g>
          );
        })}
        <line
          x1={LABEL_W + x(0)}
          x2={LABEL_W + x(0)}
          y1={0}
          y2={height}
          stroke="var(--c-axis)"
          strokeWidth={1}
        />
      </svg>
      {activeStep?.note && (
        <Tooltip
          x={LABEL_W + x(activeBar?.to ?? 0)}
          y={(active ?? 0) * ROW_H + ROW_H}
          width={width}
          title={activeStep.label}
          rows={[
            {
              label: activeStep.note,
              value: formatAmount(activeStep.amount, { signed: activeStep.kind === "effect" }),
            },
          ]}
        />
      )}
    </div>
  );
}
