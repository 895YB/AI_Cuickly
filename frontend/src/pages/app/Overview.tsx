import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import {
  ChartFrame,
  Meter,
  seriesColor,
  StackedColumns,
  StatTile,
  WATERFALL_COLORS,
  Waterfall,
  formatLongDate,
  type WaterfallStep,
} from "../../charts/index.ts";
import { EvidenceChip, StatusChip } from "../../components/chips.tsx";
import { Empty, ErrorNote, Skeleton } from "../../components/states.tsx";
import { Button, PageHeader, Section, Table, cell } from "../../components/ui.tsx";
import { api, type Overview as OverviewData } from "../../lib/api.ts";
import { formatRange } from "../../lib/dateRange.ts";
import {
  centsToAmount,
  formatAmount,
  formatCents,
  formatPercent,
  formatWholeDollars,
  percentChange,
  toCents,
} from "../../lib/money.ts";
import { formatMonth, timeAgo } from "../../lib/time.ts";
import { useDateRange } from "../../lib/useDateRange.ts";
import { useOpenDemo } from "../../lib/useOpenDemo.ts";

const QUESTION = "Where is AI money going, and is anything off?";

export function Overview() {
  const { range } = useDateRange();
  const query = useQuery({
    queryKey: ["overview", range.start, range.end],
    queryFn: ({ signal }) =>
      api<OverviewData>(`/api/v1/overview?start=${range.start}&end=${range.end}`, { signal }),
    placeholderData: keepPreviousData, // refetch keeps the frame
  });
  const data = query.data;
  const isDemo = data?.evidence === "demo";

  return (
    <div className="flex max-w-[1200px] flex-col gap-8">
      <PageHeader
        title="Overview"
        question={QUESTION}
        chips={isDemo ? <EvidenceChip evidence="demo" /> : undefined}
      />
      {query.isPending ? (
        <OverviewSkeleton />
      ) : query.isError && !data ? (
        <ErrorNote error={query.error} onRetry={() => void query.refetch()} />
      ) : data && data.evidence === "none" ? (
        <NoData data={data} />
      ) : data ? (
        <>
          {query.isError && <ErrorNote error={query.error} onRetry={() => void query.refetch()} />}
          <OverviewBody
            data={data}
            rangeLabel={range.label}
            refreshing={query.isFetching && query.isPlaceholderData}
          />
        </>
      ) : null}
    </div>
  );
}

function NoData({ data }: { data: OverviewData }) {
  const openDemo = useOpenDemo();
  if (data.integrations.length) {
    const failing = data.integrations.some((i) => i.status === "failing");
    const syncing = data.integrations.some((i) => i.status === "syncing");
    if (!failing && !syncing) return <NoSpend data={data} />;
    return (
      <Empty
        title={failing ? "The first sync did not finish" : "The first sync is running"}
        action={
          <Link
            to="/app/integrations"
            className="inline-flex h-9 items-center px-3 text-sm text-accent-text underline-offset-4 hover:underline"
          >
            {failing ? "See what went wrong" : "View sync status"}
          </Link>
        }
      >
        {failing
          ? data.alerts[0]?.detail
          : "Cairn is importing usage and cost history from your provider. Spend appears here when it finishes, usually within a few minutes."}
      </Empty>
    );
  }
  return (
    <>
      <Empty
        title="No spend data yet"
        action={
          <div className="flex flex-wrap justify-center gap-2">
            <Link
              to="/app/integrations"
              className="inline-flex h-9 items-center rounded-[2px] bg-accent px-3 text-sm font-medium text-on-accent hover:brightness-95"
            >
              Connect a provider
            </Link>
            <Button onClick={() => openDemo.mutate()} disabled={openDemo.isPending}>
              Explore the demo workspace
            </Button>
          </div>
        }
      >
        Cairn shows measured spend once OpenAI or Anthropic is connected. Until then, the demo
        workspace shows the Overview with invented, clearly labelled data.
      </Empty>
      <ErrorNote error={openDemo.error} />
    </>
  );
}

/** Synced, but nothing billed in the range: say so plainly, never "still syncing". */
function NoSpend({ data }: { data: OverviewData }) {
  const copilot = data.integrations.some((i) => i.provider.startsWith("GitHub Copilot"));
  const onlyCopilot = data.integrations.every((i) => i.provider.startsWith("GitHub Copilot"));
  const link =
    "inline-flex h-9 items-center px-3 text-sm text-accent-text underline-offset-4 hover:underline";
  return (
    <Empty
      title={onlyCopilot ? "No usage-based spend to show" : "No spend recorded in this range"}
      action={
        <div className="flex flex-wrap justify-center gap-2">
          {copilot && (
            <Link to="/app/adoption" className={link}>
              See Copilot adoption
            </Link>
          )}
          <Link to="/app/integrations" className={link}>
            View integrations
          </Link>
        </div>
      }
    >
      {onlyCopilot
        ? "GitHub Copilot is billed per seat, and GitHub does not report seat prices to Cairn. Seats and usage are on the Adoption page."
        : `Your connected providers report no AI spend from ${formatRange(data.start, data.end)}. Try a longer range, or check that the keys belong to the accounts that carry the usage.`}
    </Empty>
  );
}

function OverviewSkeleton() {
  return (
    <div aria-busy="true" aria-label="Loading overview" className="flex flex-col gap-8">
      <div className="grid grid-cols-1 gap-6 border-b border-line pb-6 sm:grid-cols-2 xl:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="flex flex-col gap-3">
            <Skeleton className="h-4 w-28" />
            <Skeleton className={i === 0 ? "h-12 w-44" : "h-8 w-32"} />
            <Skeleton className="h-3 w-24" />
          </div>
        ))}
      </div>
      <div className="grid grid-cols-1 gap-8 xl:grid-cols-3">
        <Skeleton className="h-72 xl:col-span-2" />
        <Skeleton className="h-72" />
      </div>
    </div>
  );
}

function OverviewBody({
  data,
  rangeLabel,
  refreshing,
}: {
  data: OverviewData;
  rangeLabel: string;
  refreshing: boolean;
}) {
  const evidence = data.evidence === "demo" ? "demo" : "measured";
  const chip = <EvidenceChip evidence={evidence} />;
  const totals = data.totals;
  if (!totals) return null;
  const current = toCents(totals.current);
  const previous = toCents(totals.previous);
  const change = percentChange(current, previous);
  const days = data.daily.length;

  const series = data.providers
    .slice(0, 6)
    .map((p, i) => ({ key: p, label: p, color: seriesColor(i) }));
  const peak = data.daily.reduce<{ date: string; cents: bigint } | null>((best, d) => {
    const c = Object.values(d.by_provider).reduce((a, v) => a + toCents(v), 0n);
    return !best || c > best.cents ? { date: d.date, cents: c } : best;
  }, null);

  const f = data.forecast;
  const b = data.budget;
  const a = data.attribution;
  const budgetRatio = b
    ? Number((toCents(b.month_to_date) * 1000n) / (toCents(b.amount) || 1n)) / 1000
    : 0;
  const forecastOver = f && b ? toCents(f.projected) > toCents(b.amount) : false;
  const attributedShare =
    a && current ? Number((toCents(a.attributed) * 1000n) / current) / 10 : null;

  const e = data.explanation;
  const steps: WaterfallStep[] = e
    ? [
        {
          label: "Previous",
          amount: e.previous,
          kind: "total",
          note: formatRange(data.previous_start, data.previous_end),
        },
        {
          label: "Volume",
          amount: e.volume,
          kind: "effect",
          note: "More or fewer tokens at the previous average price",
        },
        {
          label: "Mix",
          amount: e.mix,
          kind: "effect",
          note: "The same tokens spread differently across models",
        },
        {
          label: "Price",
          amount: e.price,
          kind: "effect",
          note: "Price per token changed for the same models",
        },
        {
          label: "New models",
          amount: e.new,
          kind: "effect",
          note: "Models with no spend in the previous period",
        },
        {
          label: "Current",
          amount: e.current,
          kind: "total",
          note: formatRange(data.start, data.end),
        },
      ]
    : [];

  return (
    <>
      <div
        className={`grid grid-cols-1 gap-x-8 gap-y-6 border-b border-line pb-6 sm:grid-cols-2 xl:grid-cols-4 ${refreshing ? "opacity-60" : ""}`}
      >
        <StatTile
          hero
          label={`Spend, ${rangeLabel.toLowerCase()}`}
          chips={chip}
          value={formatAmount(totals.current)}
          delta={{
            text: formatPercent(change, { signed: true }),
            direction: change === null || change === 0 ? "flat" : change > 0 ? "up" : "down",
            good: null,
            versus: `vs previous ${days} days (${formatAmount(totals.previous)})`,
          }}
        />
        {f && (
          <StatTile
            label={`Forecast, ${formatMonth(f.month)}`}
            chips={
              <>
                <EvidenceChip evidence="estimated" method={f.method} />
                {data.evidence === "demo" && chip}
              </>
            }
            value={formatWholeDollars(f.projected)}
          >
            <span className="num text-xs text-muted">
              Range {formatWholeDollars(f.low)} – {formatWholeDollars(f.high)}
            </span>
            {forecastOver && <StatusChip status="warning" label="Above budget" />}
          </StatTile>
        )}
        {b && (
          <StatTile
            label={`Budget, ${formatMonth(b.month)}`}
            chips={chip}
            value={`${Math.round(budgetRatio * 100)}% used`}
          >
            <Meter
              ratio={budgetRatio}
              label={`${Math.round(budgetRatio * 100)}% of the monthly budget used`}
            />
            <span className="num text-xs text-muted">
              {formatAmount(b.month_to_date)} of {formatAmount(b.amount)}
            </span>
          </StatTile>
        )}
        {a && (
          <StatTile
            label="Attributed to a project"
            chips={chip}
            value={attributedShare === null ? "—" : `${attributedShare.toFixed(1)}%`}
          >
            <span className="num text-xs text-muted">
              {formatAmount(a.unattributed)} unattributed
            </span>
          </StatTile>
        )}
      </div>

      <div className="grid grid-cols-1 gap-8 xl:grid-cols-3">
        <div className="xl:col-span-2">
          <ChartFrame
            title="Daily spend by provider"
            chips={chip}
            refreshing={refreshing}
            summary={`Daily AI spend by provider from ${formatLongDate(data.start)} to ${formatLongDate(data.end)}, ${formatAmount(totals.current)} in total.${
              peak
                ? ` The highest day was ${formatLongDate(peak.date)} at ${formatCents(peak.cents)}.`
                : ""
            }`}
            legend={series.map((s) => ({ label: s.label, color: s.color }))}
            table={{
              columns: ["Date", ...series.map((s) => s.label), "Total"],
              numeric: [false, ...series.map(() => true), true],
              rows: data.daily.map((d) => [
                formatLongDate(d.date),
                ...series.map((s) => formatAmount(d.by_provider[s.key] ?? "0")),
                formatCents(Object.values(d.by_provider).reduce((acc, v) => acc + toCents(v), 0n)),
              ]),
            }}
          >
            <StackedColumns
              label={`Daily spend by provider, ${rangeLabel}`}
              data={data.daily.map((d) => ({ date: d.date, values: d.by_provider }))}
              series={series}
            />
          </ChartFrame>
        </div>
        {e && (
          <div className="flex flex-col gap-3">
            <ChartFrame
              title="Why did spend change?"
              chips={chip}
              refreshing={refreshing}
              summary={e.sentence}
              legend={[
                { label: "Total", color: WATERFALL_COLORS.total },
                { label: "Increase", color: WATERFALL_COLORS.increase },
                { label: "Decrease", color: WATERFALL_COLORS.decrease },
              ]}
              table={{
                columns: ["Step", "Amount"],
                numeric: [false, true],
                rows: steps.map((s) => [
                  s.label,
                  formatAmount(s.amount, { signed: s.kind === "effect" }),
                ]),
              }}
            >
              <Waterfall
                steps={steps}
                label="Spend change from the previous period to this one, by cause"
              />
            </ChartFrame>
            <p className="text-[0.8125rem] text-muted">{e.sentence}</p>
          </div>
        )}
      </div>

      <div className="grid grid-cols-1 gap-8 border-t border-line pt-6 xl:grid-cols-3">
        <Section
          title={<span className="flex items-center gap-2">Top movers by project {chip}</span>}
        >
          <Table
            head={["Project", "Spend", "Change"]}
            caption="Projects with the largest change in spend"
          >
            {data.top_movers.slice(0, 5).map((m) => {
              const c = toCents(m.current);
              const p = toCents(m.previous);
              return (
                <tr key={m.name}>
                  <td className={cell}>{m.name}</td>
                  <td className={`${cell} num text-right`}>{formatAmount(m.current)}</td>
                  <td className={`${cell} num text-right whitespace-nowrap`}>
                    {formatAmount(centsToAmount(c - p), { signed: true })}
                    <span className="ml-2 text-xs text-muted">
                      {formatPercent(percentChange(c, p), { signed: true })}
                    </span>
                  </td>
                </tr>
              );
            })}
          </Table>
        </Section>
        <Section
          title={
            <span className="flex items-center gap-2">
              Open alerts ({data.alerts.length}) {chip}
            </span>
          }
        >
          {data.alerts.length === 0 ? (
            <p className="text-sm text-muted">No open alerts.</p>
          ) : (
            <ul className="flex flex-col divide-y divide-line border-y border-line">
              {data.alerts.map((al) => (
                <li key={al.title} className="flex flex-col gap-1 py-3">
                  <StatusChip status={al.severity} label={al.title} />
                  <p className="pl-5.5 text-[0.8125rem] text-muted">{al.detail}</p>
                </li>
              ))}
            </ul>
          )}
        </Section>
        <Section title={<span className="flex items-center gap-2">Integrations {chip}</span>}>
          <ul className="flex flex-col divide-y divide-line border-y border-line">
            {data.integrations.map((i) => (
              <li key={i.provider} className="flex items-center justify-between gap-3 py-3 text-sm">
                <span>{i.provider}</span>
                <span className="flex items-center gap-3">
                  <span className="text-xs text-muted">{timeAgo(i.last_synced_at)}</span>
                  <StatusChip status={i.status} />
                </span>
              </li>
            ))}
          </ul>
        </Section>
      </div>
    </>
  );
}
