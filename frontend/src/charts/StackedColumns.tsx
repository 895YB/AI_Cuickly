import { useState, type KeyboardEvent } from "react";
import { formatAmount, sumCents, centsToAmount } from "../lib/money.ts";
import { Tooltip } from "./ChartFrame.tsx";
import { formatLongDate, formatShortDate, niceScale, usdTickFormatter } from "./scale.ts";
import { useWidth } from "./useWidth.ts";

export type Series = { key: string; label: string; color: string };
export type StackPoint = { date: string; values: Record<string, string> };

const AXIS_W = 56;
const countFormat = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const X_BAND = 24;
const GAP = 2; // surface gap between stacked segments and between adjacent columns
const MAX_BAR = 24;
const RADIUS = 4;

/** Top-rounded rectangle (data end rounded, baseline square). */
function columnPath(x: number, y: number, w: number, h: number, r: number): string {
  const rr = Math.min(r, w / 2, h);
  return `M${x},${y + h}V${y + rr}Q${x},${y} ${x + rr},${y}H${x + w - rr}Q${x + w},${y} ${x + w},${y + rr}V${y + h}Z`;
}

/** Daily columns stacked by series. One tooltip lists every series at that day.
 *  Keyboard: focus the chart, then ←/→ (Home/End) to move between days. */
export function StackedColumns({
  data,
  series,
  height = 240,
  label,
  unit = "usd",
}: {
  data: StackPoint[];
  series: Series[];
  height?: number;
  label: string;
  /** "count" plots whole numbers (for example active users); values are integer strings. */
  unit?: "usd" | "count";
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [active, setActive] = useState<number | null>(null);
  const plotW = width - AXIS_W;
  const plotH = height - X_BAND;
  const totals = data.map((d) => sumCents(series.map((s) => d.values[s.key] ?? "0")));
  const maxTotal = Math.max(0, ...totals.map((t) => Number(t) / 100));
  const isCount = unit === "count";
  const rawScale = niceScale(isCount ? Math.max(4, maxTotal) : maxTotal);
  const scale = isCount
    ? { ...rawScale, ticks: rawScale.ticks.filter((t) => Number.isInteger(t)) }
    : rawScale;
  const tick = isCount ? (v: number) => countFormat.format(v) : usdTickFormatter(scale.max);
  const fmt = (v: string) => (isCount ? countFormat.format(Number(v)) : formatAmount(v));
  const fmtTotal = (cents: bigint) =>
    isCount ? countFormat.format(Number(cents) / 100) : formatAmount(centsToAmount(cents));
  const y = (v: number) => plotH - (v / scale.max) * plotH;
  const band = data.length ? plotW / data.length : plotW;
  const barW = Math.max(2, Math.min(MAX_BAR, band - GAP));
  const labelEvery = Math.max(1, Math.ceil(56 / band));

  const onKey = (e: KeyboardEvent) => {
    if (!data.length) return;
    const cur = active ?? data.length - 1;
    const next =
      e.key === "ArrowRight"
        ? Math.min(data.length - 1, cur + 1)
        : e.key === "ArrowLeft"
          ? Math.max(0, cur - 1)
          : e.key === "Home"
            ? 0
            : e.key === "End"
              ? data.length - 1
              : null;
    if (next === null) return;
    e.preventDefault();
    setActive(next);
  };

  const activePoint = active !== null ? data[active] : undefined;
  const activeTotal = active !== null ? (totals[active] ?? 0n) : 0n;
  return (
    <div ref={ref} className="relative w-full" onPointerLeave={() => setActive(null)}>
      <svg
        width={width}
        height={height}
        role="group"
        aria-label={`${label}. Use the left and right arrow keys to read each day.`}
        tabIndex={0}
        onKeyDown={onKey}
        onFocus={() => setActive((a) => a ?? data.length - 1)}
        onBlur={() => setActive(null)}
        className="block overflow-visible outline-offset-4"
      >
        <g transform={`translate(${AXIS_W},0)`}>
          {scale.ticks.map((t) => (
            <g key={t}>
              <line
                x1={0}
                x2={plotW}
                y1={y(t)}
                y2={y(t)}
                stroke={t === 0 ? "var(--c-axis)" : "var(--c-grid)"}
                strokeWidth={1}
                shapeRendering="crispEdges"
              />
              <text
                x={-8}
                y={y(t)}
                dy="0.32em"
                textAnchor="end"
                className="num fill-muted text-[0.6875rem]"
              >
                {tick(t)}
              </text>
            </g>
          ))}
          {data.map((d, i) => {
            const x = i * band + (band - barW) / 2;
            let base = 0;
            const segments = series
              .map((s) => ({ s, v: Number(d.values[s.key] ?? "0") }))
              .filter((seg) => seg.v > 0);
            return (
              <g key={d.date}>
                {active === i && (
                  <rect
                    x={i * band + 1}
                    y={0}
                    width={Math.max(0, band - 2)}
                    height={plotH}
                    rx={6}
                    fill="var(--c-fg)"
                    fillOpacity={0.06}
                    pointerEvents="none"
                  />
                )}
                <g
                  className="chart-rise transition-opacity duration-150"
                  style={{ animationDelay: `${Math.min(i * 14, 420)}ms` }}
                  opacity={active === null || active === i ? 1 : 0.45}
                >
                  {segments.map((seg, j) => {
                    const top = y(base + seg.v);
                    const bottom = y(base);
                    base += seg.v;
                    const isTop = j === segments.length - 1;
                    const h = Math.max(0, bottom - top - (j > 0 ? GAP : 0));
                    if (h <= 0) return null;
                    return isTop ? (
                      <path
                        key={seg.s.key}
                        d={columnPath(x, top, barW, h, RADIUS)}
                        fill={seg.s.color}
                      />
                    ) : (
                      <rect
                        key={seg.s.key}
                        x={x}
                        y={top}
                        width={barW}
                        height={h}
                        fill={seg.s.color}
                      />
                    );
                  })}
                </g>
                {i % labelEvery === (data.length - 1) % labelEvery && (
                  <text
                    x={x + barW / 2}
                    y={plotH + 16}
                    textAnchor="middle"
                    className={`num text-[0.6875rem] ${active === i ? "fill-fg" : "fill-muted"}`}
                  >
                    {formatShortDate(d.date)}
                  </text>
                )}
                {/* Hit target: the whole day band, larger than the mark. */}
                <rect
                  x={i * band}
                  y={0}
                  width={band}
                  height={plotH}
                  fill="transparent"
                  onPointerEnter={() => setActive(i)}
                  onPointerMove={() => setActive(i)}
                />
              </g>
            );
          })}
        </g>
      </svg>
      {activePoint && active !== null && (
        <Tooltip
          x={AXIS_W + active * band + band / 2}
          y={8}
          width={width}
          title={formatLongDate(activePoint.date)}
          rows={series.map((s) => ({
            label: s.label,
            value: fmt(activePoint.values[s.key] ?? "0"),
            color: s.color,
          }))}
          footer={series.length > 1 ? { label: "Total", value: fmtTotal(activeTotal) } : undefined}
        />
      )}
      <p className="sr-only" aria-live="polite">
        {activePoint && active !== null
          ? `${formatLongDate(activePoint.date)}: total ${fmtTotal(activeTotal)}. ` +
            series.map((s) => `${s.label} ${fmt(activePoint.values[s.key] ?? "0")}`).join(", ")
          : ""}
      </p>
    </div>
  );
}
