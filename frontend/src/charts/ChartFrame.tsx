import { Table2, BarChart3 } from "lucide-react";
import { useState, type ReactNode } from "react";
import { cell, Table } from "../components/ui.tsx";

export type LegendItem = { label: string; color: string; shape?: "rect" | "line" };

export function Legend({ items }: { items: LegendItem[] }) {
  if (items.length < 2) return null; // a single series is named by the title
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted" aria-label="Legend">
      {items.map((item) => (
        <li key={item.label} className="flex items-center gap-1.5">
          <span
            aria-hidden="true"
            className={item.shape === "line" ? "h-0.5 w-3 rounded" : "size-2.5 rounded-[2px]"}
            style={{ background: item.color }}
          />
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
    <figure className="flex min-w-0 flex-col gap-3" aria-label={title}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <figcaption className="flex items-center gap-2 text-sm font-medium">
          {title}
          {chips}
        </figcaption>
        <button
          type="button"
          aria-pressed={asTable}
          onClick={() => setAsTable((v) => !v)}
          className="inline-flex h-7 items-center gap-1.5 rounded-[2px] px-2 text-xs text-muted hover:bg-hover hover:text-fg"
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
  const left = Math.min(Math.max(x + 12, 0), width - 200);
  return (
    <div
      role="presentation"
      className="pointer-events-none absolute z-10 w-48 rounded-[6px] border border-line bg-raised p-2.5 text-xs shadow-[0_8px_24px_rgb(0_0_0/0.35)]"
      style={{ left, top: Math.max(0, y) }}
    >
      <p className="mb-1.5 text-muted">{title}</p>
      <ul className="flex flex-col gap-1">
        {rows.map((r) => (
          <li key={r.label} className="flex items-center gap-2">
            {r.color && (
              <span
                aria-hidden="true"
                className="h-0.5 w-3 rounded"
                style={{ background: r.color }}
              />
            )}
            <span className="num font-semibold text-fg">{r.value}</span>
            <span className="ml-auto truncate text-muted">{r.label}</span>
          </li>
        ))}
      </ul>
      {footer && (
        <p className="mt-1.5 flex border-t border-line pt-1.5">
          <span className="num font-semibold text-fg">{footer.value}</span>
          <span className="ml-auto text-muted">{footer.label}</span>
        </p>
      )}
    </div>
  );
}
