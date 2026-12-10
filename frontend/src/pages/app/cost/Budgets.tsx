import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Meter } from "../../../charts/index.ts";
import { EvidenceChip, StatusChip, type Status } from "../../../components/chips.tsx";
import { Empty, ErrorNote, Skeleton } from "../../../components/states.tsx";
import { Button, Section, Select, TextInput } from "../../../components/ui.tsx";
import {
  api,
  type Breakdown,
  type BudgetScope,
  type BudgetState,
  type Department,
  type Project,
  type SpendBudget,
  type Team,
} from "../../../lib/api.ts";
import { addDays, formatRange, todayUtc } from "../../../lib/dateRange.ts";
import { formatAmount, formatWholeDollars } from "../../../lib/money.ts";
import { can } from "../../../lib/permissions.ts";
import { useSession } from "../../../lib/sessionContext.ts";

const STATE: Record<BudgetState, { status: Status; label: string }> = {
  ok: { status: "good", label: "On track" },
  warning: { status: "warning", label: "Past a threshold" },
  at_risk: { status: "serious", label: "Forecast over budget" },
  over: { status: "critical", label: "Over budget" },
};
const SCOPES: { id: BudgetScope; label: string }[] = [
  { id: "org", label: "Whole organization" },
  { id: "department", label: "Department" },
  { id: "team", label: "Team" },
  { id: "project", label: "Project" },
  { id: "provider", label: "Provider" },
  { id: "model", label: "Model" },
];

type Draft = {
  id?: string;
  name: string;
  scope_type: BudgetScope;
  scope_ref: string;
  period: "monthly" | "quarterly";
  amount: string;
  thresholds: string;
  alert_on_forecast: boolean;
};
const EMPTY: Draft = {
  name: "",
  scope_type: "org",
  scope_ref: "",
  period: "monthly",
  amount: "",
  thresholds: "50, 80, 100",
  alert_on_forecast: true,
};

export function Budgets({ evidence }: { evidence: "measured" | "demo" }) {
  const session = useSession();
  const canWrite = can(session.currentOrg?.role, "spend:write");
  const qc = useQueryClient();
  const [draft, setDraft] = useState<Draft | null>(null);
  const budgets = useQuery({
    queryKey: ["spend", "budgets"],
    queryFn: ({ signal }) => api<SpendBudget[]>("/api/v1/budgets", { signal }),
  });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["spend"] });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/api/v1/budgets/${id}`, { method: "DELETE" }),
    onSuccess: refresh,
  });

  if (budgets.isPending) return <Skeleton className="h-48 w-full" />;
  if (budgets.isError)
    return <ErrorNote error={budgets.error} onRetry={() => void budgets.refetch()} />;
  const rows = budgets.data;
  const chip = evidence === "demo" ? <EvidenceChip evidence="demo" /> : undefined;

  return (
    <div className="flex flex-col gap-8">
      {draft ? (
        <BudgetForm
          draft={draft}
          onDone={() => {
            setDraft(null);
            refresh();
          }}
          onCancel={() => setDraft(null)}
        />
      ) : (
        canWrite && (
          <div>
            <Button variant="primary" onClick={() => setDraft(EMPTY)}>
              New budget
            </Button>
          </div>
        )
      )}
      <ErrorNote error={remove.error} />
      {rows.length === 0 ? (
        <Empty title="No budgets yet">
          A budget sets a monthly or quarterly limit for the whole organization, a department, team,
          project, provider or model. Cairn alerts owners, admins and finance in the app and by
          email when spend crosses a threshold or the forecast runs over.
          {!canWrite && " Owners, admins and finance members can create budgets."}
        </Empty>
      ) : (
        <ul className="flex flex-col divide-y divide-line border-y border-line">
          {rows.map((b) => {
            const s = b.status;
            const state = STATE[s.state];
            return (
              <li key={b.id} className="grid grid-cols-1 gap-3 py-4 lg:grid-cols-[1fr_1.2fr_auto]">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2 font-medium">
                    {b.name} {b.demo && chip}
                  </div>
                  <div className="text-xs text-muted">
                    {b.scope_label} · {b.period === "monthly" ? "Monthly" : "Quarterly"},{" "}
                    {formatRange(s.period_start, s.period_end)}
                  </div>
                  <div className="mt-1">
                    <StatusChip status={state.status} label={state.label} />
                  </div>
                </div>
                <div className="flex flex-col gap-1.5">
                  <div className="flex justify-between gap-2 text-sm">
                    <span className="num">
                      {formatAmount(s.actual)} of {formatAmount(b.amount)}
                    </span>
                    <span className="num text-muted">{s.used_pct}% used</span>
                  </div>
                  <Meter
                    ratio={Number(s.used_pct) / 100}
                    label={`${s.used_pct}% of the ${b.name} budget used`}
                  />
                  <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
                    <EvidenceChip evidence="estimated" method={s.forecast.method} />
                    Forecast {formatWholeDollars(s.forecast.point)} ({s.forecast_pct}% of budget) ·
                    alerts at {b.thresholds.join("%, ")}%
                    {b.alert_on_forecast ? " and when the forecast runs over" : ""}
                  </div>
                </div>
                {canWrite && !b.demo && (
                  <div className="flex items-start gap-1">
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() =>
                        setDraft({
                          id: b.id,
                          name: b.name,
                          scope_type: b.scope_type,
                          scope_ref: b.scope_ref ?? "",
                          period: b.period,
                          amount: b.amount,
                          thresholds: b.thresholds.join(", "),
                          alert_on_forecast: b.alert_on_forecast,
                        })
                      }
                    >
                      Edit
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={remove.isPending}
                      onClick={() => {
                        if (window.confirm(`Delete the budget "${b.name}"?`)) remove.mutate(b.id);
                      }}
                    >
                      Delete
                    </Button>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
      <p className="text-xs text-muted">
        Spend includes usage and subscriptions. Alerts are checked after every successful sync and
        fire once per threshold per period.
        {evidence === "demo" && " The demo workspace never sends alert email."}
      </p>
    </div>
  );
}

function BudgetForm({
  draft: initial,
  onDone,
  onCancel,
}: {
  draft: Draft;
  onDone: () => void;
  onCancel: () => void;
}) {
  const [d, setD] = useState<Draft>(initial);
  const needsList = ["department", "team", "project"].includes(d.scope_type);
  const options = useQuery({
    queryKey: ["directory", d.scope_type],
    queryFn: () =>
      api<(Department | Team | Project)[]>(
        `/api/v1/${d.scope_type === "department" ? "departments" : d.scope_type === "team" ? "teams" : "projects"}`,
      ),
    enabled: needsList,
  });
  // Providers and models with spend in the last 90 days, under the keys the data uses.
  const byKey = d.scope_type === "provider" || d.scope_type === "model";
  const seen = useQuery({
    queryKey: ["spend", "budget-keys", d.scope_type],
    queryFn: () => {
      const end = todayUtc();
      return api<Breakdown>(
        `/api/v1/spend/breakdown?start=${addDays(end, -89)}&end=${end}&group_by=${d.scope_type}`,
      );
    },
    enabled: byKey,
  });
  const save = useMutation({
    mutationFn: () => {
      const body = {
        name: d.name.trim(),
        scope_type: d.scope_type,
        scope_ref: d.scope_type === "org" ? null : d.scope_ref.trim(),
        period: d.period,
        amount: d.amount.trim().replace(/[$,]/g, ""),
        thresholds: d.thresholds
          .split(/[,\s]+/)
          .filter(Boolean)
          .map((t) => Number(t.replace("%", ""))),
        alert_on_forecast: d.alert_on_forecast,
      };
      return d.id
        ? api(`/api/v1/budgets/${d.id}`, { method: "PUT", body })
        : api("/api/v1/budgets", { method: "POST", body });
    },
    onSuccess: onDone,
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };
  return (
    <Section title={d.id ? "Edit budget" : "New budget"}>
      <form onSubmit={submit} className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <TextInput
          label="Name"
          required
          maxLength={120}
          value={d.name}
          onChange={(e) => setD({ ...d, name: e.target.value })}
        />
        <Select
          label="Covers"
          value={d.scope_type}
          onChange={(e) => setD({ ...d, scope_type: e.target.value as BudgetScope, scope_ref: "" })}
        >
          {SCOPES.map((s) => (
            <option key={s.id} value={s.id}>
              {s.label}
            </option>
          ))}
        </Select>
        {needsList ? (
          <Select
            label={SCOPES.find((s) => s.id === d.scope_type)?.label ?? "Scope"}
            required
            value={d.scope_ref}
            onChange={(e) => setD({ ...d, scope_ref: e.target.value })}
          >
            <option value="">Choose…</option>
            {(options.data ?? []).map((o) => (
              <option key={o.id} value={o.id}>
                {o.name}
              </option>
            ))}
          </Select>
        ) : d.scope_type === "org" ? (
          <div />
        ) : (
          <Select
            label={d.scope_type === "provider" ? "Provider" : "Model"}
            required
            value={d.scope_ref}
            onChange={(e) => setD({ ...d, scope_ref: e.target.value })}
          >
            <option value="">Choose…</option>
            {d.scope_ref && !(seen.data?.rows ?? []).some((r) => r.key === d.scope_ref) && (
              <option value={d.scope_ref}>{d.scope_ref}</option>
            )}
            {(seen.data?.rows ?? [])
              .filter((r) => r.key !== null)
              .map((r) => (
                <option key={r.key} value={r.key ?? ""}>
                  {r.label}
                </option>
              ))}
          </Select>
        )}
        <Select
          label="Period"
          value={d.period}
          onChange={(e) => setD({ ...d, period: e.target.value as Draft["period"] })}
        >
          <option value="monthly">Monthly</option>
          <option value="quarterly">Quarterly</option>
        </Select>
        <TextInput
          label="Amount (USD)"
          required
          inputMode="decimal"
          placeholder="5000.00"
          value={d.amount}
          onChange={(e) => setD({ ...d, amount: e.target.value })}
        />
        <TextInput
          label="Alert at (% of budget)"
          hint="Comma-separated, 1 to 200"
          value={d.thresholds}
          onChange={(e) => setD({ ...d, thresholds: e.target.value })}
        />
        <label className="flex items-center gap-2 text-sm sm:col-span-2 lg:col-span-3">
          <input
            type="checkbox"
            checked={d.alert_on_forecast}
            onChange={(e) => setD({ ...d, alert_on_forecast: e.target.checked })}
          />
          Also alert when the forecast for the period runs over the budget
        </label>
        <div className="flex gap-2 sm:col-span-2 lg:col-span-3">
          <Button type="submit" variant="primary" disabled={save.isPending}>
            {save.isPending ? "Saving…" : d.id ? "Save budget" : "Create budget"}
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
