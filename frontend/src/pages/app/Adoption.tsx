import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import {
  ChartFrame,
  StackedColumns,
  StatTile,
  formatLongDate,
  seriesColor,
} from "../../charts/index.ts";
import { Chip, EvidenceChip, StatusChip } from "../../components/chips.tsx";
import { Empty, ErrorNote, Skeleton } from "../../components/states.tsx";
import { Button, PageHeader, Section, Table, cell } from "../../components/ui.tsx";
import { api, type Adoption as AdoptionData, type Person, type UsageRow } from "../../lib/api.ts";
import { formatAmount } from "../../lib/money.ts";
import { NAV } from "../../lib/nav.ts";
import { can } from "../../lib/permissions.ts";
import { useSession } from "../../lib/sessionContext.ts";
import { timeAgo } from "../../lib/time.ts";
import { useDateRange } from "../../lib/useDateRange.ts";
import { useOpenDemo } from "../../lib/useOpenDemo.ts";
import { ProviderLogo, ProviderName } from "../../components/ProviderLogo.tsx";
import { anyBrand } from "../../lib/brands.ts";

const QUESTION = NAV.find((n) => n.to === "/app/adoption")?.question ?? "";
const n = new Intl.NumberFormat("en-US");
const pct = (part: number, whole: number) => (whole ? Math.round((part / whole) * 100) : 0);

function formatDay(iso: string | null): string {
  if (!iso) return "Never";
  return new Date(`${iso.slice(0, 10)}T00:00:00Z`).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  });
}

export function Adoption() {
  const { range } = useDateRange();
  const query = useQuery({
    queryKey: ["adoption", range.start, range.end],
    queryFn: ({ signal }) =>
      api<AdoptionData>(`/api/v1/adoption?start=${range.start}&end=${range.end}`, { signal }),
    placeholderData: keepPreviousData,
  });
  const data = query.data;

  return (
    <div className="flex max-w-[1200px] flex-col gap-8">
      <PageHeader
        title="Adoption"
        question={QUESTION}
        chips={data?.evidence === "demo" ? <EvidenceChip evidence="demo" /> : undefined}
      />
      {query.isPending ? (
        <div aria-busy="true" aria-label="Loading adoption" className="flex flex-col gap-6">
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-64 w-full" />
        </div>
      ) : query.isError && !data ? (
        <ErrorNote error={query.error} onRetry={() => void query.refetch()} />
      ) : data && !data.seats ? (
        <NoSeats data={data} />
      ) : data ? (
        <>
          {query.isError && <ErrorNote error={query.error} onRetry={() => void query.refetch()} />}
          <AdoptionBody
            data={data}
            rangeLabel={range.label.toLowerCase()}
            refreshing={query.isFetching && query.isPlaceholderData}
          />
        </>
      ) : null}
    </div>
  );
}

function NoSeats({ data }: { data: AdoptionData }) {
  const openDemo = useOpenDemo();
  const tool = data.tools[0];
  if (tool) {
    const failing = tool.health === "failing";
    return (
      <Empty
        title={
          failing
            ? "The GitHub Copilot sync did not finish"
            : tool.last_synced_at
              ? "No Copilot seats are assigned"
              : "The first sync is running"
        }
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
          ? "Cairn could not read seats or usage from GitHub. The Integrations page shows GitHub's answer."
          : tool.last_synced_at
            ? "GitHub reports no Copilot seats for this organization. Seats appear here after they are assigned."
            : "Cairn is importing seats and daily usage reports from GitHub. This usually takes a few minutes."}
      </Empty>
    );
  }
  return (
    <>
      <Empty
        title="No AI tool seats connected yet"
        action={
          <div className="flex flex-wrap justify-center gap-2">
            <Link
              to="/app/integrations"
              className="inline-flex h-9 items-center rounded-[2px] bg-accent px-3 text-sm font-medium text-on-accent hover:brightness-95"
            >
              Connect GitHub Copilot
            </Link>
            <Button onClick={() => openDemo.mutate()} disabled={openDemo.isPending}>
              Explore the demo workspace
            </Button>
          </div>
        }
      >
        Adoption shows who has a seat, who uses it, and which seats sit idle. Connect GitHub Copilot
        to measure it; the demo workspace shows the page with invented, clearly labelled data.
      </Empty>
      <ErrorNote error={openDemo.error} />
      {data.api_models.length > 0 && <ApiModels data={data} rangeLabel="in this range" />}
    </>
  );
}

function AdoptionBody({
  data,
  rangeLabel,
  refreshing,
}: {
  data: AdoptionData;
  rangeLabel: string;
  refreshing: boolean;
}) {
  const session = useSession();
  const canLink = can(session.currentOrg?.role, "directory:write") && data.evidence === "measured";
  const seats = data.seats ?? {
    total: 0,
    used_in_range: 0,
    idle: 0,
    new_unused: 0,
    pending_cancellation: 0,
  };
  const users = data.active_users ?? { current: 0, previous: 0 };
  const chip = <EvidenceChip evidence={data.evidence === "demo" ? "demo" : "measured"} />;
  const diff = users.current - users.previous;
  const peak = Math.max(0, ...data.daily.map((d) => d.active_users));
  const color = seriesColor(0);

  return (
    <div className={`flex flex-col gap-10 ${refreshing ? "opacity-60" : ""}`}>
      <div className="grid grid-cols-1 gap-6 border-b border-line pb-6 sm:grid-cols-2 xl:grid-cols-4">
        <StatTile
          hero
          label="Active users"
          value={n.format(users.current)}
          chips={chip}
          delta={{
            text: diff === 0 ? "No change" : `${diff > 0 ? "+" : "−"}${n.format(Math.abs(diff))}`,
            direction: diff > 0 ? "up" : diff < 0 ? "down" : "flat",
            good: diff === 0 ? null : diff > 0,
            versus: `vs ${n.format(users.previous)} the period before`,
          }}
        />
        <StatTile
          label="Seats used"
          value={`${pct(seats.used_in_range, seats.total)}%`}
          chips={chip}
        >
          <p className="text-[0.8125rem] text-muted">
            {n.format(seats.used_in_range)} of {n.format(seats.total)} seats, {rangeLabel}
          </p>
          <UsedBar ratio={seats.total ? seats.used_in_range / seats.total : 0} />
        </StatTile>
        <StatTile label={`Idle seats (${data.idle_days}+ days)`} value={n.format(seats.idle)}>
          <p className="text-[0.8125rem] text-muted">
            No use in {data.idle_days} days, as of today
          </p>
        </StatTile>
        <StatTile label="New, not used yet" value={n.format(seats.new_unused)}>
          <p className="text-[0.8125rem] text-muted">
            {seats.pending_cancellation
              ? `${n.format(seats.pending_cancellation)} pending cancellation`
              : "Assigned in the last 30 days"}
          </p>
        </StatTile>
      </div>

      <ChartFrame
        title="Daily active users"
        chips={chip}
        refreshing={refreshing}
        summary={
          peak
            ? `Up to ${n.format(peak)} people used Copilot on a single day, ${rangeLabel}. Today's report arrives tomorrow.`
            : `Nobody used Copilot ${rangeLabel}.`
        }
        table={{
          columns: ["Date", "Active users"],
          numeric: [false, true],
          rows: data.daily.map((d) => [formatLongDate(d.date), n.format(d.active_users)]),
        }}
      >
        <StackedColumns
          unit="count"
          label={`Daily active users, ${rangeLabel}`}
          data={data.daily.map((d) => ({
            date: d.date,
            values: { users: String(d.active_users) },
          }))}
          series={[{ key: "users", label: "Active users", color }]}
        />
      </ChartFrame>

      <Section title="By department">
        <Table head={["Department", "Seats", "Used", "Idle", "Used share"]}>
          {data.by_department.map((d) => (
            <tr key={d.department}>
              <td className={cell}>{d.department}</td>
              <td className={`${cell} num text-right`}>{n.format(d.seats)}</td>
              <td className={`${cell} num text-right`}>{n.format(d.used)}</td>
              <td className={`${cell} num text-right`}>{n.format(d.idle)}</td>
              <td className={`${cell} w-48`}>
                <div className="flex items-center gap-2">
                  <span className="num w-10 text-right">{pct(d.used, d.seats)}%</span>
                  <div className="flex-1">
                    <UsedBar ratio={d.seats ? d.used / d.seats : 0} />
                  </div>
                </div>
              </td>
            </tr>
          ))}
        </Table>
        {data.by_department.some((d) => d.department === "Not in the directory") && (
          <p className="text-xs text-muted">
            "Not in the directory" are seats whose GitHub login does not match a person's external
            ID.{" "}
            {canLink
              ? "Link them below."
              : "An admin can link them on this page or set external IDs in the Directory."}
          </p>
        )}
      </Section>

      <div className="grid grid-cols-1 gap-8 lg:grid-cols-3">
        <UsageTable title="Features" rows={data.features} />
        <UsageTable title="Copilot models" rows={data.models} />
        <UsageTable title="Editors" rows={data.editors} />
      </div>

      {data.api_models.length > 0 && <ApiModels data={data} rangeLabel={rangeLabel} />}

      {data.idle_seats && <IdleSeats data={data} />}
      {data.logins && canLink && <IdentityLinks data={data} />}

      <div className="flex flex-col gap-1 text-xs text-muted">
        {data.tools.map((t) => (
          <p key={t.name} className="flex flex-wrap items-center gap-2">
            {t.tool} · {t.name} <StatusChip status={t.health} />
            {t.last_synced_at && <>synced {timeAgo(t.last_synced_at)}</>}
          </p>
        ))}
        <p>
          A person counts as active on a day when they started a Copilot interaction, received
          generated code, or used chat, agent mode or the CLI. Measured from GitHub's daily usage
          reports for {formatDay(data.start)} to {formatDay(data.end)} (UTC), compared with{" "}
          {formatDay(data.previous_start)} to {formatDay(data.previous_end)}. Activity counts are
          interactions plus code generations.
        </p>
      </div>
    </div>
  );
}

/** Share of seats used. Higher is better, so this is a plain magnitude bar, not a
 *  budget meter (which turns warning-colored as it fills). */
function UsedBar({ ratio }: { ratio: number }) {
  const clamped = Math.max(0, Math.min(1, ratio));
  return (
    <div aria-hidden="true" className="h-1.5 w-full rounded-full bg-line/60">
      <div
        className="h-full rounded-full"
        style={{ width: `${clamped * 100}%`, background: seriesColor(0) }}
      />
    </div>
  );
}

function UsageTable({ title, rows }: { title: string; rows: UsageRow[] }) {
  return (
    <Section title={title}>
      {rows.length === 0 ? (
        <p className="text-sm text-muted">No activity in this range.</p>
      ) : (
        <Table head={["Name", "Users", "Activity"]}>
          {rows.slice(0, 8).map((r) => (
            <tr key={r.name}>
              <td className={`${cell} break-all`}>
                <ProviderName provider={r.name} reserve={anyBrand(rows.map((x) => x.name))} />
              </td>
              <td className={`${cell} num text-right`}>{n.format(r.users)}</td>
              <td className={`${cell} num text-right text-muted`}>{n.format(r.activity)}</td>
            </tr>
          ))}
        </Table>
      )}
    </Section>
  );
}

function ApiModels({ data, rangeLabel }: { data: AdoptionData; rangeLabel: string }) {
  return (
    <Section title={`API models in use, ${rangeLabel}`}>
      <Table head={["Model", "Requests", "Spend"]}>
        {data.api_models.slice(0, 10).map((m) => (
          <tr key={`${m.provider}:${m.model}`}>
            <td className={cell}>
              <div className="flex items-center gap-2.5">
                <ProviderLogo provider={m.provider} size={18} />
                <div>
                  <div className="font-mono text-[0.8125rem]">{m.model}</div>
                  <div className="text-xs text-muted">{m.provider}</div>
                </div>
              </div>
            </td>
            <td className={`${cell} num text-right`}>{n.format(m.requests)}</td>
            <td className={`${cell} num text-right`}>{formatAmount(m.spend)}</td>
          </tr>
        ))}
      </Table>
    </Section>
  );
}

function IdleSeats({ data }: { data: AdoptionData }) {
  const rows = data.idle_seats ?? [];
  return (
    <Section title={`Idle seats (${rows.length})`}>
      {rows.length === 0 ? (
        <p className="text-sm text-muted">Every seat was used in the last {data.idle_days} days.</p>
      ) : (
        <Table head={["Seat", "Department", "Last used", "Days idle", "Evidence"]}>
          {rows.map((s) => (
            <tr key={s.seat_id}>
              <td className={cell}>
                <div className="font-mono text-[0.8125rem]">{s.login}</div>
                <div className="text-xs text-muted">
                  {s.person ?? "Not in the directory"} · {s.tool}
                </div>
              </td>
              <td className={cell}>{s.department ?? <span className="text-muted">—</span>}</td>
              <td className={`${cell} num`}>{formatDay(s.last_used_on)}</td>
              <td className={`${cell} num text-right`}>
                {s.days_idle === null ? "—" : n.format(s.days_idle)}
              </td>
              <td className={`${cell} text-xs text-muted`}>
                <div className="flex flex-wrap items-center gap-2">
                  {s.last_used_on
                    ? `Last activity${s.last_activity_editor ? ` in ${s.last_activity_editor.split("/")[0]}` : ""}`
                    : `Assigned ${formatDay(s.assigned_at)}, never used`}
                  {s.pending_cancellation_date && (
                    <Chip title="GitHub will remove this seat at the end of the billing cycle">
                      Ends {formatDay(s.pending_cancellation_date)}
                    </Chip>
                  )}
                </div>
              </td>
            </tr>
          ))}
        </Table>
      )}
    </Section>
  );
}

function IdentityLinks({ data }: { data: AdoptionData }) {
  const qc = useQueryClient();
  const [choice, setChoice] = useState<Record<string, string>>({});
  const people = useQuery({
    queryKey: ["people", ""],
    queryFn: () => api<Person[]>("/api/v1/people?limit=1000"),
  });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["adoption"] });
  const link = useMutation({
    mutationFn: (body: { external_user_id: string; person_id: string }) =>
      api("/api/v1/identity-links", { method: "POST", body }),
    onSuccess: refresh,
  });
  const unlink = useMutation({
    mutationFn: (id: string) => api(`/api/v1/identity-links/${id}`, { method: "DELETE" }),
    onSuccess: refresh,
  });
  const logins = data.logins ?? [];
  const unmatched = logins.filter((l) => !l.person_id);
  const manual = logins.filter((l) => l.link_id);
  if (!unmatched.length && !manual.length) return null;
  return (
    <Section title="Match GitHub logins to people">
      <p className="text-sm text-muted">
        Cairn matches a login to a person only when the person's external ID equals the login, or
        when you link them here. It never guesses from names or emails.
      </p>
      <ErrorNote error={link.error ?? unlink.error ?? people.error} />
      <Table head={["GitHub login", "Person", ""]}>
        {[...unmatched, ...manual].map((l) => (
          <tr key={l.external_user_id}>
            <td className={`${cell} font-mono text-[0.8125rem]`}>{l.login}</td>
            <td className={cell}>
              {l.link_id ? (
                l.person
              ) : (
                <select
                  aria-label={`Person for ${l.login}`}
                  className="h-8 max-w-64 rounded-[2px] border border-line bg-surface px-2 text-sm"
                  value={choice[l.external_user_id] ?? ""}
                  onChange={(e) =>
                    setChoice((c) => ({ ...c, [l.external_user_id]: e.target.value }))
                  }
                >
                  <option value="">Choose a person…</option>
                  {(people.data ?? []).map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.full_name ?? p.email}
                    </option>
                  ))}
                </select>
              )}
            </td>
            <td className={`${cell} text-right`}>
              {l.link_id ? (
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={unlink.isPending}
                  onClick={() => l.link_id && unlink.mutate(l.link_id)}
                >
                  Unlink
                </Button>
              ) : (
                <Button
                  size="sm"
                  disabled={!choice[l.external_user_id] || link.isPending}
                  onClick={() => {
                    const personId = choice[l.external_user_id];
                    if (personId)
                      link.mutate({ external_user_id: l.external_user_id, person_id: personId });
                  }}
                >
                  Link
                </Button>
              )}
            </td>
          </tr>
        ))}
      </Table>
    </Section>
  );
}
