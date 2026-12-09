import { useState, type ReactNode } from "react";
import {
  ChartFrame,
  Meter,
  seriesColor,
  Sparkline,
  StackedColumns,
  StatTile,
  Waterfall,
  WATERFALL_COLORS,
} from "../charts/index.ts";
import { Chip, EvidenceChip, StatusChip } from "../components/chips.tsx";
import { CommandPalette } from "../components/CommandPalette.tsx";
import { DateRangePicker } from "../components/DateRangePicker.tsx";
import { Wordmark } from "../components/Logo.tsx";
import { Banner, Empty, ErrorNote, Skeleton } from "../components/states.tsx";
import { TabPanel, Tabs } from "../components/Tabs.tsx";
import { Button, PageHeader, Select, Table, TextInput, cell } from "../components/ui.tsx";
import { ApiError } from "../lib/api.ts";
import { formatAmount } from "../lib/money.ts";
import { COST_DAYS, LATEST_MONTH, monthSteps } from "./home/demoData.ts";

const SEMANTIC = [
  "page",
  "surface",
  "raised",
  "line",
  "fg",
  "muted",
  "accent",
  "accent-text",
  "good",
  "warning",
  "serious",
  "critical",
];
const SERIES = ["series-1", "series-2", "series-3", "series-4", "series-5", "series-6"];

function Block({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section
      className="flex flex-col gap-4 border-t border-line py-10"
      aria-labelledby={`g-${title}`}
    >
      <h2 id={`g-${title}`} className="eyebrow">
        {title}
      </h2>
      {children}
    </section>
  );
}

/** The same content rendered on both themes, side by side. */
function BothThemes({ children }: { children: ReactNode }) {
  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
      {(["dark", "paper"] as const).map((t) => (
        <div
          key={t}
          data-theme={t}
          className="flex flex-col gap-4 rounded-[6px] border border-line bg-page p-5"
        >
          <span className="eyebrow">{t}</span>
          {children}
        </div>
      ))}
    </div>
  );
}

function Swatches({ names }: { names: string[] }) {
  return (
    <ul className="grid grid-cols-3 gap-3 sm:grid-cols-4">
      {names.map((n) => (
        <li key={n} className="flex flex-col gap-1.5 text-xs">
          <span
            className="h-10 rounded-[2px] border border-line"
            style={{ background: `var(--c-${n})` }}
          />
          <span className="num text-muted">{n}</span>
        </li>
      ))}
    </ul>
  );
}

/** Component gallery: every primitive, state and chart in both themes. Not indexed. */
export function DesignGallery() {
  const [tab, setTab] = useState<"one" | "two">("one");
  const [palette, setPalette] = useState(false);
  const series = ["OpenAI", "Anthropic", "Google"].map((p, i) => ({
    key: p,
    label: p,
    color: seriesColor(i),
  }));
  const steps = monthSteps(LATEST_MONTH);

  return (
    <div data-theme="dark" className="min-h-screen bg-page">
      <title>Design system · Cairn</title>
      <meta name="robots" content="noindex" />
      <main id="content" className="mx-auto max-w-[1200px] px-6 py-10">
        <PageHeader
          title="Cairn design system"
          question="Tokens, primitives, states and the chart kit, on dark and paper. Every figure here is demo data."
          actions={<Wordmark />}
        />

        <Block title="Color tokens">
          <BothThemes>
            <Swatches names={SEMANTIC} />
            <p className="text-xs text-muted">
              Categorical series, fixed order, never cycled (validated for color-vision deficiency
              on each surface):
            </p>
            <Swatches names={SERIES} />
          </BothThemes>
        </Block>

        <Block title="Typography">
          <BothThemes>
            <p className="display text-5xl">Know what every AI dollar buys.</p>
            <p className="text-2xl font-semibold tracking-[-0.01em]">Page title · Geist 600</p>
            <p className="text-sm">
              Body and UI text · Geist 400 at 14px. The business question sits under every page
              title.
            </p>
            <p className="num text-sm">
              $61,420.12 · $3,010.00 · 0.0062 — Geist Mono, tabular figures
            </p>
            <p className="eyebrow">Eyebrow label</p>
          </BothThemes>
        </Block>

        <Block title="Buttons and fields">
          <BothThemes>
            <div className="flex flex-wrap gap-2">
              <Button variant="primary">Primary</Button>
              <Button>Secondary</Button>
              <Button variant="ghost">Ghost</Button>
              <Button variant="danger">Danger</Button>
              <Button disabled>Disabled</Button>
              <Button size="sm">Small</Button>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <TextInput
                label="Work email"
                placeholder="you@company.com"
                hint="We'll never share it."
              />
              <TextInput
                label="With an error"
                defaultValue="not-an-email"
                error="Enter a work email address."
              />
              <Select label="Role" defaultValue="finance">
                <option value="finance">Finance</option>
                <option value="viewer">Viewer</option>
              </Select>
            </div>
          </BothThemes>
        </Block>

        <Block title="Evidence and status">
          <BothThemes>
            <div className="flex flex-wrap items-center gap-3">
              <EvidenceChip evidence="estimated" method="Trailing 7-day average." />
              <EvidenceChip evidence="demo" />
              <Chip>Planned</Chip>
            </div>
            <div className="flex flex-wrap gap-4">
              <StatusChip status="good" />
              <StatusChip status="warning" />
              <StatusChip status="serious" />
              <StatusChip status="critical" />
              <StatusChip status="stale" />
            </div>
          </BothThemes>
        </Block>

        <Block title="States">
          <BothThemes>
            <div className="flex flex-col gap-2">
              <Skeleton className="h-4 w-40" />
              <Skeleton className="h-10 w-64" />
            </div>
            <Empty
              title="No spend data yet"
              action={<Button variant="primary">Connect a provider</Button>}
            >
              What's missing, and the single action that fixes it.
            </Empty>
            <ErrorNote
              error={
                new ApiError(503, {
                  detail: "The service is temporarily unavailable.",
                  trace_id: "4f2a9c1e",
                })
              }
              onRetry={() => undefined}
            />
            <Banner kind="demo">
              <strong>DEMO DATA</strong>{" "}
              <span className="text-muted">Every figure is invented.</span>
            </Banner>
            <Banner kind="stale">Google data is stale: last synced 26 hours ago.</Banner>
          </BothThemes>
        </Block>

        <Block title="Navigation">
          <div className="flex flex-wrap items-center gap-4">
            <DateRangePicker />
            <Button onClick={() => setPalette(true)}>Open command palette</Button>
          </div>
          <Tabs
            tabs={[
              { id: "one", label: "First tab" },
              { id: "two", label: "Second tab" },
            ]}
            value={tab}
            onChange={setTab}
            label="Example"
            idPrefix="gallery"
          />
          <TabPanel idPrefix="gallery" value={tab}>
            <p className="text-sm text-muted">Arrow keys, Home and End move between tabs.</p>
          </TabPanel>
          {palette && (
            <CommandPalette
              onClose={() => setPalette(false)}
              searchPeople={false}
              onPerson={() => undefined}
              commands={["Overview", "Cost", "Members", "Directory"].map((l) => ({
                id: l,
                label: l,
                group: "Pages",
                run: () => undefined,
              }))}
            />
          )}
        </Block>

        <Block title="Table">
          <Table head={["Project", "Spend", "Change"]}>
            {[
              ["Support Assistant", "3010.00", "+71%"],
              ["Search Rerank", "1180.75", "+22%"],
            ].map(([p, s, c]) => (
              <tr key={p}>
                <td className={cell}>{p}</td>
                <td className={`${cell} num text-right`}>{formatAmount(s ?? "0")}</td>
                <td className={`${cell} num text-right`}>{c}</td>
              </tr>
            ))}
          </Table>
        </Block>

        <Block title="Figures and charts">
          <BothThemes>
            <div className="grid grid-cols-2 gap-6">
              <StatTile
                hero
                label="Spend, last 30 days"
                chips={<EvidenceChip evidence="demo" />}
                value="$42,180.55"
                delta={{
                  text: "+18.0%",
                  direction: "up",
                  good: null,
                  versus: "vs previous 30 days",
                }}
              />
              <StatTile label="Budget, December" value="71% used">
                <Meter ratio={0.71} label="71% of budget used" />
                <Sparkline values={[3, 4, 3.5, 5, 4.8, 6, 6.4, 6.1, 7, 7.4, 7.2, 8]} />
              </StatTile>
            </div>
            <ChartFrame
              title="Daily spend by provider"
              chips={<EvidenceChip evidence="demo" />}
              summary="Fourteen days of demo spend by provider."
              legend={series}
              table={{
                columns: ["Date", ...series.map((s) => s.label)],
                numeric: [false, true, true, true],
                rows: COST_DAYS.map((d) => [
                  d.date,
                  ...series.map((s) => formatAmount(d.values[s.key] ?? "0")),
                ]),
              }}
            >
              <StackedColumns
                data={COST_DAYS}
                series={series}
                label="Daily spend by provider, demo"
                height={200}
              />
            </ChartFrame>
            <ChartFrame
              title="Why did spend change?"
              chips={<EvidenceChip evidence="demo" />}
              summary={LATEST_MONTH.sentence}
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
              <Waterfall steps={steps} label="Spend change by cause, demo" />
            </ChartFrame>
          </BothThemes>
        </Block>
      </main>
    </div>
  );
}
