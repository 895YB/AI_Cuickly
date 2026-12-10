import { Table2, BarChart3 } from "lucide-react";
import { useState, type ReactNode } from "react";
import { cell, Table } from "../components/ui.tsx";
import { ProviderLogo } from "../components/ProviderLogo.tsx";
import { brandOf } from "../lib/brands.ts";

export type LegendItem = { label: string; color: string; shape?: "rect" | "line" };

export function Legend({ items }: { items: LegendItem[] }) {
  if (items.length < 2) return null; // a single series is named by the title
  return (
    <ul className="flex flex-wrap gap-1.5 text-xs text-muted" aria-label="Legend">
      {items.map((item) => (
        <li
          key={item.label}
          className="flex h-6 items-center gap-1.5 rounded-full border border-line px-2.5"
        >
          <span
            aria-hidden="true"
            className={item.shape === "line" ? "h-0.5 w-3 rounded" : "size-2 rounded-full"}
            style={{ background: item.color }}
          />
          {brandOf(item.label) && <ProviderLogo provider={item.label} size={12} />}
          {item.label}
        </li>
      ))}
    </ul>
  );
}

export type TableView = { columns: string[]; rows: (string | ReactNode)[][]; numeric?: boolean[] };

/** Title, evidence, legend, the chart, and its table twin behind a "View as table" toggle.
 *  `summary` is the one-sentence description read by screen readers. */
export function ChartFrame({
  title,
  chips,
  summary,
  legend,
  table,
  children,
  refreshing = false,
}: {
  title: string;
  chips?: ReactNode;
  summary: string;
  legend?: LegendItem[];
  table: TableView;
  children: ReactNode;
  refreshing?: boolean;
}) {
  const [asTable, setAsTable] = useState(false);
  return (
    <figure
      className="flex min-w-0 flex-col gap-4 rounded-xl border border-line bg-surface p-5 shadow-[inset_0_1px_0_rgb(255_255_255/0.04),0_1px_2px_rgb(0_0_0/0.2)]"
      aria-label={title}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <figcaption className="flex items-center gap-2 text-[0.9375rem] font-medium tracking-[-0.01em]">
          {title}
          {chips}
        </figcaption>
        <button
          type="button"
          aria-pressed={asTable}
          onClick={() => setAsTable((v) => !v)}
          className="inline-flex h-7 items-center gap-1.5 rounded-full border border-line px-2.5 text-xs text-muted transition-colors hover:bg-hover hover:text-fg"
        >
          {asTable ? (
            <BarChart3 aria-hidden="true" className="size-3.5" />
          ) : (
            <Table2 aria-hidden="true" className="size-3.5" />
          )}
          {asTable ? "View as chart" : "View as table"}
        </button>
      </div>
      <p className="sr-only">{summary}</p>
      {legend && !asTable && <Legend items={legend} />}
      <div
        className={`transition-opacity duration-200 ${refreshing ? "opacity-50" : ""}`}
        aria-busy={refreshing}
      >
        {asTable ? (
          <div className="max-h-96 overflow-y-auto">
            <Table head={table.columns} caption={title}>
              {table.rows.map((row, i) => (
                <tr key={i}>
                  {row.map((value, j) => (
                    <td key={j} className={`${cell} ${table.numeric?.[j] ? "num text-right" : ""}`}>
                      {value}
                    </td>
                  ))}
                </tr>
              ))}
            </Table>
          </div>
        ) : (
          children
        )}
      </div>
    </figure>
  );
}

const TOOLTIP_W = 208; // w-52

/** Shared tooltip shell: values lead, labels follow; line keys, not boxes. */
export function Tooltip({
  x,
  y,
  width,
  title,
  rows,
  footer,
}: {
  x: number;
  y: number;
  width: number;
  title: string;
  rows: { label: string; value: string; color?: string }[];
  footer?: { label: string; value: string };
}) {
  // Right of the point, flipped to its left near the edge; never outside the chart.
  const left = x + 12 + TOOLTIP_W > width ? Math.max(0, x - 12 - TOOLTIP_W) : Math.max(0, x + 12);
  return (
    <div
      role="presentation"
      className="pointer-events-none absolute z-10 w-52 rounded-lg border border-line bg-raised/90 p-3 text-xs shadow-[0_16px_40px_-12px_rgb(0_0_0/0.6)] backdrop-blur-md"
      style={{ left, top: Math.max(0, y) }}
    >
      <p className="mb-2 font-medium text-fg">{title}</p>
      <ul className="flex flex-col gap-1.5">
        {rows.map((r) => (
          <li key={r.label} className="flex items-center gap-2">
            {r.color && (
              <span
                aria-hidden="true"
                className="size-2 shrink-0 rounded-full"
                style={{ background: r.color }}
              />
            )}
            <span className="num font-semibold text-fg">{r.value}</span>
            <span className="ml-auto truncate text-muted">{r.label}</span>
          </li>
        ))}
      </ul>
      {footer && (
        <p className="mt-2 flex border-t border-line pt-2">
          <span className="num font-semibold text-fg">{footer.value}</span>
          <span className="ml-auto text-muted">{footer.label}</span>
        </p>
      )}
    </div>
  );
}
