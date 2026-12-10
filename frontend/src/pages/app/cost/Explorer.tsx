import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router";
import {
  ChartFrame,
  StackedColumns,
  StatTile,
  Waterfall,
  formatLongDate,
  providerColor,
  seriesColor,
} from "../../../charts/index.ts";
import { EvidenceChip } from "../../../components/chips.tsx";
import { ErrorNote, Skeleton } from "../../../components/states.tsx";
import { Section, Select, Table, cell } from "../../../components/ui.tsx";
import {
  api,
  type Breakdown,
  type Dimension,
  type SpendExplanation,
  type SpendForecast,
  type SpendSummary,
  type Timeseries,
} from "../../../lib/api.ts";
import { formatRange } from "../../../lib/dateRange.ts";
import { explanationSteps } from "../../../lib/explain.ts";
import {
  centsToAmount,
  formatAmount,
  formatCents,
  formatPercent,
  formatWholeDollars,
  percentChange,
  toCents,
} from "../../../lib/money.ts";
import { useDateRange } from "../../../lib/useDateRange.ts";
import { ProviderName } from "../../../components/ProviderLogo.tsx";
import { anyBrand } from "../../../lib/brands.ts";

export type Source = "" | "usage" | "subscription";

const DIMENSIONS: { id: Dimension; label: string }[] = [
  { id: "provider", label: "Provider" },
  { id: "model", label: "Model" },
  { id: "department", label: "Department" },
  { id: "team", label: "Team" },
  { id: "project", label: "Project" },
  { id: "api_key", label: "API key" },
  { id: "token_type", label: "Token type" },
  { id: "source", label: "Usage or subscription" },
  { id: "tool", label: "Tool" },
];
const SPLIT: { label: string; keys: string[] }[] = [
  { label: "Input", keys: ["input"] },
  { label: "Output", keys: ["output"] },
  { label: "Cached", keys: ["cache_read", "cache_write"] },
  { label: "Seats & other", keys: ["seat", "other"] },
];

function bandNote(f: SpendForecast): string {
  if (f.band === "backtest" && f.backtest?.mape_pct)
    return `Range from ${f.backtest.origins} past forecasts · typical 7-day error ${f.backtest.mape_pct}%`;
  if (f.band === "fallback") return "Too little history to backtest: range from recent variation";
  return "Not enough history for a range yet";
}

export function Explorer({ summary, refreshing }: { summary: SpendSummary; refreshing: boolean }) {
  const { range } = useDateRange();
  const [params, setParams] = useSearchParams();
  const groupBy = (params.get("group") ?? "provider") as Dimension;
  const interval = (params.get("interval") ?? "day") as "day" | "week" | "month";
  const source = (params.get("source") ?? "") as Source;
  const set = (key: string, value: string, fallback: string) =>
    setParams(
      (p) => {
        const q = new URLSearchParams(p);
        if (value === fallback) q.delete(key);
        else q.set(key, value);
        return q;
      },
      { replace: true },
    );
  const base = `start=${range.start}&end=${range.end}${source ? `&source=${source}` : ""}`;

  const series = useQuery({
    queryKey: ["spend", "timeseries", range.start, range.end, groupBy, interval, source],
    queryFn: ({ signal }) =>
      api<Timeseries>(`/api/v1/spend/timeseries?${base}&group_by=${groupBy}&interval=${interval}`, {
        signal,
      }),
    placeholderData: keepPreviousData,
  });
  const breakdown = useQuery({
    queryKey: ["spend", "breakdown", range.start, range.end, groupBy, source],
    queryFn: ({ signal }) =>
      api<Breakdown>(`/api/v1/spend/breakdown?${base}&group_by=${groupBy}`, { signal }),
    placeholderData: keepPreviousData,
  });
  const explain = useQuery({
    queryKey: ["spend", "explain", range.start, range.end, source],
    queryFn: ({ signal }) => api<SpendExplanation>(`/api/v1/spend/explain?${base}`, { signal }),
    placeholderData: keepPreviousData,
  });

  const demo = summary.evidence === "demo";
  const chip = demo ? <EvidenceChip evidence="demo" /> : undefined;
  const total = toCents(summary.total);
  const previous = toCents(summary.previous);
  const change = total - previous;
  const f = summary.forecast;
  const groupLabel = DIMENSIONS.find((d) => d.id === groupBy)?.label ?? groupBy;
  const subsShare = total ? Number((toCents(summary.subscriptions) * 1000n) / total) / 10 : 0;

  return (
    <div className={`flex flex-col gap-10 ${refreshing ? "opacity-60" : ""}`}>
      <div className="grid grid-cols-1 gap-6 border-b border-line pb-6 sm:grid-cols-2 xl:grid-cols-4">
        <StatTile
          hero
          label="AI spend"
          value={formatAmount(summary.total)}
          chips={chip}
          delta={{
            text: formatAmount(centsToAmount(change), { signed: true }),
            direction: change > 0n ? "up" : change < 0n ? "down" : "flat",
            good: null,
            versus: `vs ${formatAmount(summary.previous)}, ${formatRange(summary.previous_start, summary.previous_end)}`,
          }}
        />
        <StatTile
          label="Month-end forecast"
          value={formatWholeDollars(f.point)}
          chips={
            <>
              <EvidenceChip evidence="estimated" method={f.method} />
              {chip}
            </>
          }
        >
          <span className="num text-xs text-muted">
            {f.band === "none"
              ? `${formatAmount(f.actual)} through ${formatLongDate(f.data_through)}`
              : `Range ${formatWholeDollars(f.low)} – ${formatWholeDollars(f.high)} · ${formatAmount(f.actual)} through ${formatLongDate(f.data_through)}`}
          </span>
          <span className="text-xs text-muted">{bandNote(f)}</span>
        </StatTile>
        <StatTile label="Subscriptions" value={formatAmount(summary.subscriptions)} chips={chip}>
          <span className="num text-xs text-muted">
            {subsShare.toFixed(1)}% of spend · spread evenly over each billing period
          </span>
        </StatTile>
        <StatTile label="Without an owner" value={formatAmount(summary.unattributed)} chips={chip}>
          <span className="text-xs text-muted">Usage not matched to a project</span>
        </StatTile>
      </div>

      <div className="flex flex-wrap items-end gap-3">
        <div className="w-48">
          <Select
            label="Group by"
            value={groupBy}
            onChange={(e) => set("group", e.target.value, "provider")}
          >
            {DIMENSIONS.map((d) => (
              <option key={d.id} value={d.id}>
                {d.label}
              </option>
            ))}
          </Select>
        </div>
        <div className="w-36">
          <Select
            label="Interval"
            value={interval}
            onChange={(e) => set("interval", e.target.value, "day")}
          >
            <option value="day">Daily</option>
            <option value="week">Weekly</option>
            <option value="month">Monthly</option>
          </Select>
        </div>
        <div className="w-48">
          <Select
            label="Spend type"
            value={source}
            onChange={(e) => set("source", e.target.value, "")}
          >
            <option value="">All spend</option>
            <option value="usage">Usage-based (API)</option>
            <option value="subscription">Subscriptions</option>
          </Select>
        </div>
      </div>

      <SpendChart
        query={series.data}
        error={series.error}
        groupLabel={groupLabel}
        byProvider={groupBy === "provider"}
        chip={chip}
        refreshing={series.isFetching && series.isPlaceholderData}
      />

      <BreakdownTable data={breakdown.data} error={breakdown.error} groupLabel={groupLabel} />
      <Explanation data={explain.data} error={explain.error} chip={chip} />
    </div>
  );
}

function SpendChart({
  query,
  error,
  groupLabel,
  byProvider,
  chip,
  refreshing,
}: {
  query: Timeseries | undefined;
  error: unknown;
  groupLabel: string;
  /** Providers keep fixed colors; other dimensions are colored in their listed order. */
  byProvider: boolean;
  chip: React.ReactNode;
  refreshing: boolean;
}) {
  if (!query) return error ? <ErrorNote error={error} /> : <Skeleton className="h-72 w-full" />;
  const series = query.series.map((s, i) => ({
    key: s.key,
    label: s.label,
    color:
      s.key === "__other__"
        ? "var(--c-muted)"
        : byProvider
          ? providerColor(s.label)
          : seriesColor(i),
  }));
  const totals = query.points.map((p) =>
    Object.values(p.values).reduce((acc, v) => acc + toCents(v), 0n),
  );
  const sum = totals.reduce((a, b) => a + b, 0n);
  const unit = { day: "Daily", week: "Weekly", month: "Monthly" }[query.interval];
  return (
    <ChartFrame
      title={`${unit} spend by ${groupLabel.toLowerCase()}`}
      chips={chip}
      refreshing={refreshing}
      summary={`${unit} AI spend by ${groupLabel.toLowerCase()}, ${formatCents(sum)} in total. Weeks start on Monday; the first and last bars can be partial.`}
      legend={series.map((s) => ({ label: s.label, color: s.color }))}
      table={{
        columns: ["Period", ...series.map((s) => s.label), "Total"],
        numeric: [false, ...series.map(() => true), true],
        rows: query.points.map((p, i) => [
          formatLongDate(p.date),
          ...series.map((s) => formatAmount(p.values[s.key] ?? "0")),
          formatCents(totals[i] ?? 0n),
        ]),
      }}
    >
      {query.points.length ? (
        <StackedColumns
          label={`${unit} AI spend by ${groupLabel.toLowerCase()}`}
          data={query.points}
          series={series}
        />
      ) : (
        <p className="py-12 text-center text-sm text-muted">No spend in this range.</p>
      )}
    </ChartFrame>
  );
}

function BreakdownTable({
  data,
  error,
  groupLabel,
}: {
  data: Breakdown | undefined;
  error: unknown;
  groupLabel: string;
}) {
  if (!data) return error ? <ErrorNote error={error} /> : <Skeleton className="h-64 w-full" />;
  const showSplit = data.group_by !== "token_type" && data.group_by !== "source";
  const part = (row: Breakdown["rows"][number], keys: string[]) =>
    keys.reduce((acc, k) => acc + toCents(row.split[k] ?? "0"), 0n);
  return (
    <Section title={`Spend by ${groupLabel.toLowerCase()}`}>
      {data.rows.length === 0 ? (
        <p className="text-sm text-muted">No spend in this range.</p>
      ) : (
        <Table
          head={[
            groupLabel,
            "Spend",
            "Change",
            "Share",
            ...(showSplit ? SPLIT.map((s) => s.label) : []),
          ]}
          caption={`Spend by ${groupLabel.toLowerCase()} with the change from the previous period`}
        >
          {data.rows.map((r, _i, all) => {
            const c = toCents(r.cost);
            const p = toCents(r.previous);
            return (
              <tr key={r.key ?? "none"}>
                <td className={`${cell} max-w-56 break-words`}>
                  <ProviderName provider={r.label} reserve={anyBrand(all.map((x) => x.label))} />
                  {r.tokens > 0 && (
                    <div
                      className={`num text-xs text-muted ${anyBrand(all.map((x) => x.label)) ? "pl-6" : ""}`}
                    >
                      {new Intl.NumberFormat("en-US", { notation: "compact" }).format(r.tokens)}{" "}
                      tokens
                    </div>
                  )}
                </td>
                <td className={`${cell} num text-right`}>{formatAmount(r.cost)}</td>
                <td className={`${cell} num text-right whitespace-nowrap`}>
                  {formatAmount(centsToAmount(c - p), { signed: true })}
                  <span className="ml-1 text-xs text-muted">
                    {formatPercent(percentChange(c, p), { signed: true })}
                  </span>
                </td>
                <td className={`${cell} num text-right text-muted`}>{r.share_pct}%</td>
                {showSplit &&
                  SPLIT.map((s) => {
                    const v = part(r, s.keys);
                    return (
                      <td key={s.label} className={`${cell} num text-right text-muted`}>
                        {v ? formatCents(v) : "—"}
                      </td>
                    );
                  })}
              </tr>
            );
          })}
        </Table>
      )}
      <p className="text-xs text-muted">
        Token split from the providers' cost line items (input, output, cached). "Seats &amp; other"
        covers subscriptions and charges such as web search. Change compares with{" "}
        {formatRange(data.previous_start, data.previous_end)}.
      </p>
    </Section>
  );
}

function Explanation({
  data,
  error,
  chip,
}: {
  data: SpendExplanation | undefined;
  error: unknown;
  chip: React.ReactNode;
}) {
  if (!data) return error ? <ErrorNote error={error} /> : <Skeleton className="h-64 w-full" />;
  const e = data.effects;
  const steps = explanationSteps(
    { amount: data.previous, note: formatRange(data.base_start, data.base_end) },
    { amount: data.current, note: formatRange(data.start, data.end) },
    e,
  );
  return (
    <div className="grid grid-cols-1 gap-x-10 gap-y-4 border-t border-line pt-6 lg:grid-cols-2">
      <ChartFrame
        title="Why spend changed"
        chips={chip}
        summary={data.sentence}
        table={{
          columns: ["Step", "Amount"],
          numeric: [false, true],
          rows: [
            ["Previous", formatAmount(data.previous)],
            ["Volume", formatAmount(e.volume, { signed: true })],
            ["Mix", formatAmount(e.mix, { signed: true })],
            ["Price", formatAmount(e.price, { signed: true })],
            ["New models", formatAmount(e.new, { signed: true })],
            ["Stopped", formatAmount(e.discontinued, { signed: true })],
            ["Seat count", formatAmount(e.seats_count, { signed: true })],
            ["Seat price", formatAmount(e.seats_price, { signed: true })],
            ["Current", formatAmount(data.current)],
          ],
        }}
      >
        <Waterfall steps={steps} label="Spend change from the previous period, by cause" />
      </ChartFrame>
      <div className="flex flex-col gap-4 lg:pt-10">
        <p className="text-sm">{data.sentence}</p>
        {data.movers.length > 0 && (
          <Table head={["Biggest movers", "Before", "Now"]}>
            {data.movers.slice(0, 5).map((m) => (
              <tr key={m.name}>
                <td className={`${cell} break-words`}>
                  <ProviderName provider={m.name} />
                </td>
                <td className={`${cell} num text-right text-muted`}>{formatAmount(m.previous)}</td>
                <td className={`${cell} num text-right`}>{formatAmount(m.current)}</td>
              </tr>
            ))}
          </Table>
        )}
        <p className="text-xs text-muted">
          {data.method}
          {toCents(data.rounding_residual) !== 0n &&
            ` Rounding moved ${formatAmount(data.rounding_residual, { signed: true })} into price.`}
        </p>
      </div>
    </div>
  );
}
