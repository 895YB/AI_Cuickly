import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Chip, EvidenceChip } from "../../../components/chips.tsx";
import { Empty, ErrorNote, Skeleton } from "../../../components/states.tsx";
import { Button, Section, Select, Table, TextInput, cell } from "../../../components/ui.tsx";
import { api, type Subscription, type SubscriptionImport, type Team } from "../../../lib/api.ts";
import { todayUtc } from "../../../lib/dateRange.ts";
import { formatAmount, formatCents, sumCents } from "../../../lib/money.ts";
import { can } from "../../../lib/permissions.ts";
import { useSession } from "../../../lib/sessionContext.ts";

const n = new Intl.NumberFormat("en-US");

function day(iso: string | null): string {
  if (!iso) return "—";
  return new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  });
}

export function Subscriptions({ evidence }: { evidence: "measured" | "demo" }) {
  const session = useSession();
  const canWrite = can(session.currentOrg?.role, "spend:write");
  const qc = useQueryClient();
  const [adding, setAdding] = useState(false);
  const [importing, setImporting] = useState(false);
  const [changing, setChanging] = useState<string | null>(null);
  const subs = useQuery({
    queryKey: ["spend", "subscriptions"],
    queryFn: ({ signal }) => api<Subscription[]>("/api/v1/subscriptions", { signal }),
  });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["spend"] });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/api/v1/subscriptions/${id}`, { method: "DELETE" }),
    onSuccess: refresh,
  });

  if (subs.isPending) return <Skeleton className="h-48 w-full" />;
  if (subs.isError) return <ErrorNote error={subs.error} onRetry={() => void subs.refetch()} />;
  const rows = subs.data;
  const monthly = rows.filter((s) => s.active).map((s) => s.monthly_cost);

  return (
    <div className="flex flex-col gap-8">
      {canWrite && !adding && !importing && (
        <div className="flex flex-wrap gap-2">
          <Button variant="primary" onClick={() => setAdding(true)}>
            Add subscription
          </Button>
          <Button onClick={() => setImporting(true)}>Import CSV</Button>
        </div>
      )}
      {adding && (
        <SubscriptionForm
          onDone={() => {
            setAdding(false);
            refresh();
          }}
          onCancel={() => setAdding(false)}
        />
      )}
      {importing && (
        <ImportPanel
          onDone={() => {
            setImporting(false);
            refresh();
          }}
          onCancel={() => setImporting(false)}
        />
      )}
      <ErrorNote error={remove.error} />
      {rows.length === 0 ? (
        <Empty title="No subscriptions recorded">
          Record seat-based AI subscriptions here (chat assistants, coding assistants and similar)
          so they count in every Cost view next to usage-based API spend. Add them one by one or
          import a CSV. Prices are what you enter, in USD; Cairn never assumes a vendor's price.
        </Empty>
      ) : (
        <Section
          title={
            <span className="flex items-center gap-2">
              {rows.length} subscription{rows.length === 1 ? "" : "s"}
              {evidence === "demo" && <EvidenceChip evidence="demo" />}
            </span>
          }
          aside={
            monthly.length > 0 && (
              <span className="num text-sm text-muted">
                {formatCents(sumCents(monthly))} a month, active now
              </span>
            )
          }
        >
          <Table
            head={["Subscription", "Owner", "Seats", "Price per seat", "Per month", "Dates", ""]}
          >
            {rows.map((s) => (
              <tr key={s.id} className="align-top">
                <td className={cell}>
                  <div className="font-medium">{s.name}</div>
                  <div className="text-xs text-muted">
                    {s.vendor}
                    {s.plan ? ` · ${s.plan}` : ""}
                  </div>
                  {s.read_only && <EvidenceChip evidence="demo" />}
                  {!s.active && <Chip className="mt-1">Ended</Chip>}
                </td>
                <td className={`${cell} text-sm`}>
                  {s.owner_label ?? <span className="text-muted">No owner</span>}
                </td>
                <td className={`${cell} num text-right`}>
                  {n.format(s.quantity)}
                  {s.synced_seats !== null && (
                    <div className="text-xs text-muted">{n.format(s.synced_seats)} assigned</div>
                  )}
                </td>
                <td className={`${cell} num text-right`}>
                  {formatAmount(s.unit_price)}
                  <div className="text-xs text-muted">
                    {s.billing_period === "annual" ? "a year" : "a month"}
                  </div>
                </td>
                <td className={`${cell} num text-right`}>{formatAmount(s.monthly_cost)}</td>
                <td className={`${cell} text-xs text-muted`}>
                  From {day(s.start_date)}
                  {s.end_date && <div>Until {day(s.end_date)}</div>}
                  {s.renewal_date && <div>Renews {day(s.renewal_date)}</div>}
                  {s.terms.length > 1 && (
                    <div>
                      {s.terms.length - 1} seat or price change{s.terms.length > 2 ? "s" : ""}
                    </div>
                  )}
                </td>
                <td className={`${cell} text-right whitespace-nowrap`}>
                  {canWrite && !s.read_only && (
                    <>
                      <Button size="sm" variant="ghost" onClick={() => setChanging(s.id)}>
                        Change
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={remove.isPending}
                        onClick={() => {
                          if (
                            window.confirm(
                              `Delete "${s.name}"? Its cost disappears from every period. To stop it from a date on, use Change and set an end date instead.`,
                            )
                          )
                            remove.mutate(s.id);
                        }}
                      >
                        Delete
                      </Button>
                    </>
                  )}
                </td>
              </tr>
            ))}
          </Table>
        </Section>
      )}
      {changing && (
        <ChangeTerms
          sub={rows.find((s) => s.id === changing)}
          onDone={() => {
            setChanging(null);
            refresh();
          }}
          onCancel={() => setChanging(null)}
        />
      )}
      <p className="text-xs text-muted">
        Each subscription's cost is spread evenly over the days of its billing period, so a monthly
        invoice shows as a daily amount and an annual one as 1/365 a day. Seat or price changes
        apply from their date on.
      </p>
    </div>
  );
}

function SubscriptionForm({ onDone, onCancel }: { onDone: () => void; onCancel: () => void }) {
  const [f, setF] = useState({
    name: "",
    vendor: "",
    plan: "",
    billing_period: "monthly",
    unit_price: "",
    quantity: "",
    start_date: todayUtc(),
    renewal_date: "",
    team_id: "",
  });
  const teams = useQuery({ queryKey: ["teams"], queryFn: () => api<Team[]>("/api/v1/teams") });
  const save = useMutation({
    mutationFn: () =>
      api("/api/v1/subscriptions", {
        method: "POST",
        body: {
          name: f.name.trim(),
          vendor: f.vendor.trim(),
          plan: f.plan.trim() || null,
          billing_period: f.billing_period,
          unit_price: f.unit_price.trim().replace(/[$,]/g, ""),
          quantity: Number(f.quantity),
          start_date: f.start_date,
          renewal_date: f.renewal_date || null,
          team_id: f.team_id || null,
        },
      }),
    onSuccess: onDone,
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };
  return (
    <Section title="Add subscription">
      <form onSubmit={submit} className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <TextInput
          label="Name"
          required
          maxLength={120}
          value={f.name}
          onChange={(e) => setF({ ...f, name: e.target.value })}
        />
        <TextInput
          label="Vendor"
          required
          maxLength={120}
          value={f.vendor}
          onChange={(e) => setF({ ...f, vendor: e.target.value })}
        />
        <TextInput
          label="Plan (optional)"
          maxLength={120}
          value={f.plan}
          onChange={(e) => setF({ ...f, plan: e.target.value })}
        />
        <Select
          label="Billed"
          value={f.billing_period}
          onChange={(e) => setF({ ...f, billing_period: e.target.value })}
        >
          <option value="monthly">Monthly</option>
          <option value="annual">Annually</option>
        </Select>
        <TextInput
          label="Price per seat (USD)"
          hint={f.billing_period === "annual" ? "Per seat per year" : "Per seat per month"}
          required
          inputMode="decimal"
          value={f.unit_price}
          onChange={(e) => setF({ ...f, unit_price: e.target.value })}
        />
        <TextInput
          label="Seats"
          required
          type="number"
          min={0}
          value={f.quantity}
          onChange={(e) => setF({ ...f, quantity: e.target.value })}
        />
        <TextInput
          label="Start date"
          type="date"
          required
          value={f.start_date}
          onChange={(e) => setF({ ...f, start_date: e.target.value })}
        />
        <TextInput
          label="Renewal date (optional)"
          type="date"
          value={f.renewal_date}
          onChange={(e) => setF({ ...f, renewal_date: e.target.value })}
        />
        <Select
          label="Team (optional)"
          value={f.team_id}
          onChange={(e) => setF({ ...f, team_id: e.target.value })}
        >
          <option value="">No team</option>
          {(teams.data ?? []).map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
            </option>
          ))}
        </Select>
        <div className="flex gap-2 sm:col-span-2 lg:col-span-3">
          <Button type="submit" variant="primary" disabled={save.isPending}>
            {save.isPending ? "Saving…" : "Add subscription"}
          </Button>
          <Button variant="ghost" onClick={onCancel}>
            Cancel
          </Button>
        </div>
      </form>
      <ErrorNote error={save.error} />
    </Section>
  );
}

function ChangeTerms({
  sub,
  onDone,
  onCancel,
}: {
  sub: Subscription | undefined;
  onDone: () => void;
  onCancel: () => void;
}) {
  const [f, setF] = useState({
    effective_from: todayUtc(),
    unit_price: sub?.unit_price ?? "",
    quantity: String(sub?.quantity ?? ""),
    end_date: sub?.end_date ?? "",
  });
  const save = useMutation({
    mutationFn: async () => {
      if (!sub) return;
      if (f.unit_price !== sub.unit_price || f.quantity !== String(sub.quantity))
        await api(`/api/v1/subscriptions/${sub.id}/terms`, {
          method: "POST",
          body: {
            effective_from: f.effective_from,
            unit_price: f.unit_price.replace(/[$,]/g, ""),
            quantity: Number(f.quantity),
          },
        });
      if ((f.end_date || null) !== sub.end_date)
        await api(`/api/v1/subscriptions/${sub.id}`, {
          method: "PUT",
          body: {
            name: sub.name,
            vendor: sub.vendor,
            plan: sub.plan,
            end_date: f.end_date || null,
            renewal_date: sub.renewal_date,
            department_id: sub.department_id,
            team_id: sub.team_id,
            project_id: sub.project_id,
            integration_id: sub.integration_id,
            notes: sub.notes,
          },
        });
    },
    onSuccess: onDone,
  });
  if (!sub) return null;
  return (
    <Section title={`Change ${sub.name}`}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
        className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4"
      >
        <TextInput
          label="Seats"
          type="number"
          min={0}
          value={f.quantity}
          onChange={(e) => setF({ ...f, quantity: e.target.value })}
        />
        <TextInput
          label="Price per seat (USD)"
          inputMode="decimal"
          value={f.unit_price}
          onChange={(e) => setF({ ...f, unit_price: e.target.value })}
        />
        <TextInput
          label="From"
          type="date"
          min={sub.start_date}
          value={f.effective_from}
          onChange={(e) => setF({ ...f, effective_from: e.target.value })}
        />
        <TextInput
          label="End date (optional)"
          type="date"
          min={sub.start_date}
          value={f.end_date}
          onChange={(e) => setF({ ...f, end_date: e.target.value })}
        />
        <div className="flex gap-2 sm:col-span-2 lg:col-span-4">
          <Button type="submit" variant="primary" disabled={save.isPending}>
            {save.isPending ? "Saving…" : "Save change"}
          </Button>
          <Button variant="ghost" onClick={onCancel}>
            Cancel
          </Button>
        </div>
      </form>
      <ErrorNote error={save.error} />
    </Section>
  );
}

function ImportPanel({ onDone, onCancel }: { onDone: () => void; onCancel: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<SubscriptionImport | null>(null);
  const run = useMutation({
    mutationFn: (apply: boolean) => {
      const form = new FormData();
      if (file) form.append("file", file);
      return api<SubscriptionImport>(`/api/v1/subscriptions/import?apply=${apply}`, {
        method: "POST",
        form,
      });
    },
    onSuccess: (data) => {
      setResult(data);
      if (data.applied) onDone();
    },
  });
  return (
    <Section title="Import subscriptions from CSV">
      <p className="text-sm text-muted">
        Required columns: <code>name, vendor, unit_price_usd, quantity, start_date</code>. Optional:{" "}
        <code>plan, billing_period</code> (monthly or annual),{" "}
        <code>end_date, renewal_date, department, team, project, notes</code>. Amounts are USD;
        dates look like 2026-12-31. A row with an existing subscription's name records a seat or
        price change from its start date. Nothing is saved until every row is valid.
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <input
          type="file"
          accept=".csv,text/csv"
          aria-label="CSV file"
          className="text-sm"
          onChange={(e) => {
            setFile(e.target.files?.[0] ?? null);
            setResult(null);
          }}
        />
        <Button disabled={!file || run.isPending} onClick={() => run.mutate(false)}>
          Check file
        </Button>
        <Button
          variant="primary"
          disabled={!file || run.isPending || !result || result.errors.length > 0}
          onClick={() => run.mutate(true)}
        >
          Import
        </Button>
        <Button variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
      </div>
      <ErrorNote error={run.error} />
      {result && (
        <div className="flex flex-col gap-2 text-sm">
          {result.errors.length ? (
            <Table head={["Row", "Column", "Problem"]}>
              {result.errors.map((e) => (
                <tr key={`${e.row}-${e.field}`}>
                  <td className={`${cell} num`}>{e.row}</td>
                  <td className={`${cell} font-mono text-[0.8125rem]`}>{e.field}</td>
                  <td className={cell}>{e.message}</td>
                </tr>
              ))}
            </Table>
          ) : (
            <p>
              Ready: {result.created} new, {result.updated} seat or price changes.
            </p>
          )}
          {result.warnings.map((w) => (
            <p key={w} className="text-muted">
              {w}
            </p>
          ))}
        </div>
      )}
    </Section>
  );
}
