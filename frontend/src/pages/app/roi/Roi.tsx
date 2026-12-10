/** ROI, thin and honest: measured unit costs first, then a clearly separate estimate whose
 * every input says whether it was measured, assumed or entered. */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { TeamScopeNote } from "../../../components/TeamScopeNote.tsx";
import { useState } from "react";
import { Link } from "react-router";
import { StatTile } from "../../../charts/index.ts";
import { Chip, EvidenceChip } from "../../../components/chips.tsx";
import { Banner, Empty, ErrorNote, Skeleton } from "../../../components/states.tsx";
import {
  Button,
  PageHeader,
  Section,
  Select,
  Table,
  TextInput,
  cell,
} from "../../../components/ui.tsx";
import {
  ApiError,
  api,
  type RoiAssumptions,
  type RoiAssumptionsHistory,
  type RoiDimension,
  type RoiEstimate,
  type RoiInput,
  type UnitMetrics,
} from "../../../lib/api.ts";
import { formatAmount } from "../../../lib/money.ts";
import { NAV } from "../../../lib/nav.ts";
import { can } from "../../../lib/permissions.ts";
import { useSession } from "../../../lib/sessionContext.ts";
import { useDateRange } from "../../../lib/useDateRange.ts";
import { ProviderName } from "../../../components/ProviderLogo.tsx";
import { anyBrand } from "../../../lib/brands.ts";

const QUESTION = NAV.find((n) => n.to === "/app/roi")?.question ?? "";
const n = new Intl.NumberFormat("en-US");
const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });
const DIMENSIONS: Record<RoiDimension, string> = {
  model: "Model",
  provider: "Provider",
  project: "Project",
  team: "Team",
  department: "Department",
  token_type: "Token type",
};
const SOURCE: Record<RoiInput["source"], string> = {
  measured: "Measured",
  assumed: "Your assumption",
  entered: "Subscription price",
};
const money = (v: string | null) => (v === null ? "—" : formatAmount(v));

export function Roi() {
  const { range } = useDateRange();
  const [group, setGroup] = useState<RoiDimension>("model");
  const metrics = useQuery({
    queryKey: ["roi", "unit-metrics", range.start, range.end, group],
    queryFn: ({ signal }) =>
      api<UnitMetrics>(
        `/api/v1/roi/unit-metrics?start=${range.start}&end=${range.end}&group_by=${group}`,
        { signal },
      ),
    placeholderData: keepPreviousData,
  });
  const demo = metrics.data?.evidence === "demo";
  return (
    <div className="flex max-w-[1200px] flex-col gap-10">
      <PageHeader
        title="ROI"
        question={QUESTION}
        chips={demo ? <EvidenceChip evidence="demo" /> : undefined}
      />
      <TeamScopeNote />
      <p className="max-w-3xl text-sm text-muted">
        Measured figures come from synced usage and activity and the prices you entered. Estimated
        figures also depend on assumptions you set, and every one is marked <Chip>EST</Chip>. The
        two are never added together.
      </p>
      {metrics.isPending ? (
        <Skeleton className="h-48 w-full" />
      ) : metrics.isError && !metrics.data ? (
        <ErrorNote error={metrics.error} onRetry={() => void metrics.refetch()} />
      ) : metrics.data ? (
        <Measured data={metrics.data} group={group} onGroup={setGroup} />
      ) : null}
      <Estimated />
    </div>
  );
}

// ---------------------------------------------------------------- measured

function Measured({
  data,
  group,
  onGroup,
}: {
  data: UnitMetrics;
  group: RoiDimension;
  onGroup: (g: RoiDimension) => void;
}) {
  const tool = data.tools[0];
  const nothing = data.all_usage.tokens === 0 && data.tools.length === 0;
  return (
    <Section
      title={
        <span className="flex items-center gap-2">
          Measured unit costs {data.evidence === "demo" && <EvidenceChip evidence="demo" />}
        </span>
      }
    >
      {nothing ? (
        <Empty
          title="No usage in this range"
          action={
            <Link className="text-sm text-accent-text underline" to="/app/integrations">
              Connect a provider
            </Link>
          }
        >
          Unit costs appear once a provider has synced token usage, or a seat-based tool has synced
          activity.
        </Empty>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-6 border-y border-line py-5 sm:grid-cols-3">
            <StatTile
              label="Cost per 1M tokens, all API usage"
              value={money(data.all_usage.per_million)}
            >
              <p className="text-[0.8125rem] text-muted">
                {formatAmount(data.all_usage.token_cost)} over{" "}
                {compact.format(data.all_usage.tokens)} tokens
              </p>
            </StatTile>
            {tool ? (
              <>
                <StatTile label={`Cost per seat, ${tool.name}`} value={money(tool.per_seat)}>
                  <p className="text-[0.8125rem] text-muted">{n.format(tool.seats)} seats</p>
                </StatTile>
                <StatTile
                  label={`Cost per active user, ${tool.name}`}
                  value={money(tool.per_active_user)}
                >
                  <p className="text-[0.8125rem] text-muted">
                    {n.format(tool.active_users)} active of {n.format(tool.seats)}
                  </p>
                </StatTile>
              </>
            ) : (
              <p className="text-sm text-muted sm:col-span-2">
                No seat-based tool is connected, so there is no cost per seat or per active user.
              </p>
            )}
          </div>

          <div className="flex flex-wrap items-end justify-between gap-3 pt-2">
            <h3 className="text-sm font-medium">Cost per 1M tokens</h3>
            <div className="w-48">
              <Select
                label="Group by"
                value={group}
                onChange={(e) => onGroup(e.target.value as RoiDimension)}
              >
                {Object.entries(DIMENSIONS).map(([k, label]) => (
                  <option key={k} value={k}>
                    {label}
                  </option>
                ))}
              </Select>
            </div>
          </div>
          <Table
            head={[DIMENSIONS[group], "Token cost", "Tokens", "Per 1M tokens"]}
            caption="Cost per million tokens"
          >
            {data.tokens.map((r) => (
              <tr key={r.key ?? "none"}>
                <td className={cell}>
                  <ProviderName
                    provider={r.label}
                    reserve={anyBrand(data.tokens.map((x) => x.label))}
                  />
                </td>
                <td className={`${cell} num text-right`}>{formatAmount(r.token_cost)}</td>
                <td className={`${cell} num text-right`}>{n.format(r.tokens)}</td>
                <td className={`${cell} num text-right`}>{money(r.per_million)}</td>
              </tr>
            ))}
          </Table>

          {data.tools.length > 0 && (
            <>
              <h3 className="pt-4 text-sm font-medium">Seat-based tools</h3>
              <Table
                head={[
                  "Tool",
                  "Seats",
                  "Active users",
                  "Active user-days",
                  "Cost",
                  "Per seat",
                  "Per active user",
                ]}
                caption="Seat-based tools"
              >
                {data.tools.map((t) => (
                  <tr key={t.name}>
                    <td className={cell}>
                      {t.name}
                      {t.cost === null && (
                        <p className="text-xs text-muted">
                          No price yet.{" "}
                          <Link
                            className="text-accent-text underline"
                            to="/app/cost?tab=subscriptions"
                          >
                            Link a subscription
                          </Link>{" "}
                          to this tool.
                        </p>
                      )}
                    </td>
                    <td className={`${cell} num text-right`}>{n.format(t.seats)}</td>
                    <td className={`${cell} num text-right`}>{n.format(t.active_users)}</td>
                    <td className={`${cell} num text-right`}>{n.format(t.active_user_days)}</td>
                    <td className={`${cell} num text-right`}>{money(t.cost)}</td>
                    <td className={`${cell} num text-right`}>{money(t.per_seat)}</td>
                    <td className={`${cell} num text-right`}>{money(t.per_active_user)}</td>
                  </tr>
                ))}
              </Table>
            </>
          )}
          <p className="text-xs text-muted">{data.method}</p>
        </>
      )}
    </Section>
  );
}

// ---------------------------------------------------------------- estimated

function Estimated() {
  const { range } = useDateRange();
  const session = useSession();
  const canWrite = can(session.currentOrg?.role, "spend:write");
  const estimate = useQuery({
    queryKey: ["roi", "estimate", range.start, range.end],
    queryFn: ({ signal }) =>
      api<RoiEstimate>(`/api/v1/roi/estimate?start=${range.start}&end=${range.end}`, { signal }),
    placeholderData: keepPreviousData,
  });
  const assumptions = useQuery({
    queryKey: ["roi", "assumptions"],
    queryFn: ({ signal }) => api<RoiAssumptionsHistory>("/api/v1/roi/assumptions", { signal }),
  });
  const e = estimate.data;
  return (
    <section
      aria-labelledby="roi-estimated"
      className="flex flex-col gap-5 border border-dashed border-line"
    >
      <div className="est-hatch flex flex-wrap items-center gap-2 border-b border-dashed border-line px-4 py-3">
        <h2 id="roi-estimated" className="text-sm font-medium">
          Estimated value
        </h2>
        <EvidenceChip evidence="estimated" method={e?.formula} />
        <span className="text-[0.8125rem] text-muted">
          An estimate from your assumptions, not a measurement.
        </span>
      </div>
      <div className="flex flex-col gap-6 px-4 pb-5">
        {estimate.isPending ? (
          <Skeleton className="h-32 w-full" />
        ) : estimate.isError && !e ? (
          <ErrorNote error={estimate.error} onRetry={() => void estimate.refetch()} />
        ) : e && !e.assumptions ? (
          <Empty title="No estimate yet">
            Cairn does not supply default assumptions.{" "}
            {canWrite
              ? "Enter how many minutes a tool saves per active day and your loaded hourly cost below."
              : "An owner, admin or finance member can enter them."}
          </Empty>
        ) : e ? (
          <EstimateBody e={e} />
        ) : null}
        {assumptions.data && <Assumptions data={assumptions.data} canWrite={canWrite} />}
        {assumptions.isError && <ErrorNote error={assumptions.error} />}
      </div>
    </section>
  );
}

function EstimateBody({ e }: { e: RoiEstimate }) {
  const est = <EvidenceChip evidence="estimated" method={e.formula} />;
  if (e.tools.length === 0)
    return (
      <Empty title="Nothing to estimate yet">
        {e.scope} Connect GitHub Copilot on the Integrations page to see an estimate.
      </Empty>
    );
  return (
    <>
      {e.assumptions?.example && (
        <Banner kind="demo">
          Example assumptions for the demo workspace ({e.assumptions.minutes_saved_per_active_day}{" "}
          minutes a day at {formatAmount(e.assumptions.loaded_hourly_cost_usd)} an hour). They are
          not a benchmark.
        </Banner>
      )}
      <div className="grid grid-cols-1 gap-6 sm:grid-cols-3">
        <StatTile label="Estimated value of time saved" value={money(e.total_value)} chips={est} />
        <StatTile label="Tool cost" value={money(e.total_cost)}>
          <p className="text-[0.8125rem] text-muted">
            {e.data === "demo"
              ? "From the demo subscriptions"
              : "From the subscriptions you entered"}
          </p>
        </StatTile>
        {e.tools.length === 1 && (
          <StatTile
            label="Break-even, minutes per active day"
            value={e.tools[0]?.break_even_minutes ?? "—"}
          >
            <p className="text-[0.8125rem] text-muted">
              Saves more than this and it pays for itself, at your hourly cost
            </p>
          </StatTile>
        )}
      </div>
      {e.tools.map((t) => (
        <div key={t.name} className="flex flex-col gap-3">
          <h3 className="text-sm font-medium">{t.name}</h3>
          <Table head={["Input", "Value", "Source"]} caption={`Inputs for ${t.name}`}>
            {t.inputs.map((i) => (
              <tr key={i.name}>
                <td className={cell}>{i.name}</td>
                <td className={`${cell} num text-right`}>
                  {/cost/i.test(i.name) ? formatAmount(i.value) : n.format(Number(i.value))}
                </td>
                <td className={cell}>
                  {i.source === "assumed" ? (
                    <span className="inline-flex items-center gap-2">
                      {SOURCE[i.source]} <Chip>EST</Chip>
                    </span>
                  ) : (
                    SOURCE[i.source]
                  )}
                </td>
              </tr>
            ))}
          </Table>
          <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1 text-sm sm:grid-cols-4">
            <dt className="text-muted">Hours saved</dt>
            <dd className="num whitespace-nowrap">
              {t.hours_saved} {est}
            </dd>
            <dt className="text-muted">Value minus cost</dt>
            <dd className="num whitespace-nowrap">
              {money(t.net)} {t.net !== null && est}
            </dd>
            {e.tools.length > 1 && (
              <>
                <dt className="text-muted">Estimated value</dt>
                <dd className="num whitespace-nowrap">
                  {formatAmount(t.value)} {est}
                </dd>
                <dt className="text-muted">Break-even minutes</dt>
                <dd className="num">{t.break_even_minutes ?? "—"}</dd>
              </>
            )}
          </dl>
          {t.cost === null && (
            <p className="text-xs text-muted">
              No subscription is linked to this tool, so there is no cost to compare against.
            </p>
          )}
        </div>
      ))}
      <p className="text-xs text-muted">
        {e.formula} {e.scope}
      </p>
    </>
  );
}

// ---------------------------------------------------------------- assumptions

function Assumptions({ data, canWrite }: { data: RoiAssumptionsHistory; canWrite: boolean }) {
  return (
    <div className="flex flex-col gap-4 border-t border-dashed border-line pt-5">
      <h3 className="text-sm font-medium">Assumptions</h3>
      {canWrite ? (
        <AssumptionsForm current={data.current} />
      ) : data.current ? (
        <p className="text-sm text-muted">
          {data.current.minutes_saved_per_active_day} minutes saved per active day, at{" "}
          {formatAmount(data.current.loaded_hourly_cost_usd)} an hour. Only owners, admins and
          finance can change them.
        </p>
      ) : null}
      {data.history.length > 0 && (
        <Table
          head={["Version", "Minutes per active day", "Hourly cost", "Note", "Saved by", "Saved"]}
          caption="Assumption history"
        >
          {data.history.map((h) => (
            <tr key={h.version}>
              <td className={`${cell} num`}>v{h.version}</td>
              <td className={`${cell} num text-right`}>{h.minutes_saved_per_active_day}</td>
              <td className={`${cell} num text-right`}>{formatAmount(h.loaded_hourly_cost_usd)}</td>
              <td className={cell}>{h.note ?? "—"}</td>
              <td className={cell}>{h.created_by ?? "—"}</td>
              <td className={cell}>
                {h.created_at ? new Date(h.created_at).toLocaleString("en-US") : "—"}
              </td>
            </tr>
          ))}
        </Table>
      )}
    </div>
  );
}

function AssumptionsForm({ current }: { current: RoiAssumptions | null }) {
  const qc = useQueryClient();
  const real = current && !current.example ? current : null;
  const [f, setF] = useState({
    minutes: real?.minutes_saved_per_active_day ?? "",
    rate: real?.loaded_hourly_cost_usd ?? "",
    note: "",
  });
  const save = useMutation({
    mutationFn: () =>
      api<RoiAssumptions>("/api/v1/roi/assumptions", {
        method: "PUT",
        body: {
          minutes_saved_per_active_day: f.minutes.trim(),
          loaded_hourly_cost_usd: f.rate.replace(/[$,\s]/g, ""),
          note: f.note.trim() || null,
        },
      }),
    onSuccess: () => {
      setF((x) => ({ ...x, note: "" }));
      void qc.invalidateQueries({ queryKey: ["roi"] });
    },
  });
  const invalid = save.error instanceof ApiError && save.error.status === 422;
  return (
    <form
      className="grid grid-cols-1 gap-4 sm:grid-cols-4"
      onSubmit={(ev) => {
        ev.preventDefault();
        save.mutate();
      }}
    >
      <TextInput
        label="Minutes saved per active day"
        hint="0 to 480, per person, on days they use the tool"
        inputMode="decimal"
        required
        value={f.minutes}
        onChange={(ev) => setF({ ...f, minutes: ev.target.value })}
      />
      <TextInput
        label="Loaded hourly cost (USD)"
        hint="Salary plus overhead, per hour"
        inputMode="decimal"
        required
        value={f.rate}
        onChange={(ev) => setF({ ...f, rate: ev.target.value })}
      />
      <TextInput
        label="Note (optional)"
        hint="Where the numbers come from"
        maxLength={500}
        value={f.note}
        onChange={(ev) => setF({ ...f, note: ev.target.value })}
      />
      <div className="flex items-start sm:pt-6">
        <Button type="submit" variant="primary" disabled={save.isPending}>
          {save.isPending ? "Saving…" : "Save as new version"}
        </Button>
      </div>
      {invalid ? (
        <p className="text-sm text-critical sm:col-span-4">
          Check the values: minutes from 0 to 480 with one decimal at most, and an hourly cost above
          $0 with cents at most.
        </p>
      ) : (
        save.error && (
          <div className="sm:col-span-4">
            <ErrorNote error={save.error} />
          </div>
        )
      )}
    </form>
  );
}
