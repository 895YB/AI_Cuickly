/** Model comparison: your measured cost per 1M tokens next to the list price you entered. */
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { Empty, ErrorNote, Skeleton } from "../../../components/states.tsx";
import { Table, cell } from "../../../components/ui.tsx";
import { api, type LabRow, type ModelLab as Lab } from "../../../lib/api.ts";
import { formatRange } from "../../../lib/dateRange.ts";
import { formatAmount } from "../../../lib/money.ts";

const STALE_DAYS = 90;
const TYPES: Record<string, string> = {
  input: "Input",
  output: "Output",
  cache_read: "Cache read",
  cache_write: "Cache write",
};

function tokens(row: LabRow): string {
  const total = Object.values(row.tokens).reduce((a, b) => a + b, 0);
  return total ? total.toLocaleString("en-US") : "—";
}

function rates(values: Record<string, string>) {
  const keys = Object.keys(TYPES).filter((k) => values[k]);
  if (!keys.length) return <span className="text-muted">—</span>;
  return (
    <ul className="text-[0.8125rem]">
      {keys.map((k) => (
        <li key={k} className="whitespace-nowrap">
          <span className="text-muted">{TYPES[k]}</span>{" "}
          <span className="num">
            {values[k]?.startsWith("$") ? values[k] : formatAmount(values[k] ?? "0")}
          </span>
        </li>
      ))}
    </ul>
  );
}

export function ModelLab() {
  const lab = useQuery({
    queryKey: ["optimize", "models"],
    queryFn: ({ signal }) => api<Lab>("/api/v1/optimization/models", { signal }),
  });
  if (lab.isPending) return <Skeleton className="h-48 w-full" />;
  if (lab.isError) return <ErrorNote error={lab.error} onRetry={() => void lab.refetch()} />;
  const data = lab.data;

  return (
    <div className="flex flex-col gap-4">
      <p className="max-w-3xl text-sm text-muted">
        Measured figures are from your usage, {formatRange(data.window_start, data.window_end)}.
        List prices are the ones entered in the{" "}
        <Link to="/app/optimization?tab=prices" className="text-accent-text underline">
          price catalog
        </Link>
        ; Cairn ships none. “Same tokens at list price” prices your own token mix, so a gap usually
        means discounts, credits or a price that has changed.
      </p>
      {data.rows.length === 0 ? (
        <Empty title="No model usage yet">
          Connect a provider with usage reports, or enter prices in the catalog.
        </Empty>
      ) : (
        <Table
          head={[
            "Model",
            "Tokens",
            "Measured cost",
            "Measured per 1M tokens",
            "List price per 1M tokens",
            "Same tokens at list price",
            "Latency",
            "Quality",
          ]}
          caption="Models compared"
        >
          {data.rows.map((r) => (
            <tr key={`${r.provider}:${r.model}`}>
              <td className={cell}>
                <span className="font-medium">{r.model}</span>
                <span className="block text-xs text-muted">
                  {r.provider_label}
                  {r.in_use ? "" : " · not used in this period"}
                </span>
              </td>
              <td className={`${cell} num text-right`}>{tokens(r)}</td>
              <td className={`${cell} num text-right`}>
                {r.measured_cost ? formatAmount(r.measured_cost) : "—"}
              </td>
              <td className={cell}>{rates(r.measured_per_m)}</td>
              <td className={cell}>
                {r.catalog ? (
                  <>
                    {rates({
                      input: r.catalog.input_per_m,
                      output: r.catalog.output_per_m,
                      ...(r.catalog.cache_read_per_m
                        ? { cache_read: r.catalog.cache_read_per_m }
                        : {}),
                      ...(r.catalog.cache_write_per_m
                        ? { cache_write: r.catalog.cache_write_per_m }
                        : {}),
                    })}
                    <a
                      href={r.catalog.source_url}
                      target="_blank"
                      rel="noreferrer noopener"
                      className="text-xs text-accent-text underline"
                    >
                      Source, checked {r.catalog.checked_on}
                    </a>
                    {r.catalog.age_days > STALE_DAYS && (
                      <span className="block text-xs text-warning">
                        Checked {r.catalog.age_days} days ago
                      </span>
                    )}
                  </>
                ) : (
                  <span className="text-muted">Not in the catalog</span>
                )}
              </td>
              <td className={`${cell} num text-right`}>
                {r.catalog_cost ? formatAmount(r.catalog_cost) : "—"}
              </td>
              <td className={`${cell} text-muted`}>Not measured</td>
              <td className={`${cell} text-muted`}>Not measured</td>
            </tr>
          ))}
        </Table>
      )}
      <p className="text-xs text-muted">
        Latency: {data.latency} Quality: {data.quality}
      </p>
    </div>
  );
}
