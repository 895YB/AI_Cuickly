/** Rules-based recommendations: the estimate, its formula and inputs, and the decision. */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { EvidenceChip, StatusChip, type Status } from "../../../components/chips.tsx";
import { Empty, ErrorNote, Skeleton } from "../../../components/states.tsx";
import { Button, Select, Table, TextInput, cell } from "../../../components/ui.tsx";
import {
  api,
  type Confidence,
  type RecAction,
  type RecRule,
  type RecStatus,
  type Recommendation,
  type Recommendations as RecommendationsData,
} from "../../../lib/api.ts";
import { formatRange } from "../../../lib/dateRange.ts";
import { formatAmount } from "../../../lib/money.ts";
import { can } from "../../../lib/permissions.ts";
import { useSession } from "../../../lib/sessionContext.ts";

const STATUS: Record<RecStatus, { status: Status; label: string }> = {
  open: { status: "warning", label: "Open" },
  accepted: { status: "syncing", label: "Accepted" },
  realized: { status: "good", label: "Realized" },
  dismissed: { status: "paused", label: "Dismissed" },
};
const RULES: Record<RecRule, string> = {
  unused_seats: "Unused seats",
  duplicate_tools: "Duplicate tools",
  idle_keys: "Idle API keys",
  model_mix: "Cheaper model candidates",
  budget_risk: "Budget risk",
};
const CONFIDENCE: Record<Confidence, string> = { high: "High", medium: "Medium", low: "Low" };
const KIND = { savings: "Saving", hygiene: "Security hygiene", risk: "Risk" } as const;

function date(value: string | null): string {
  return value ? value.slice(0, 10) : "";
}

export function Recommendations() {
  const session = useSession();
  const canWrite = can(session.currentOrg?.role, "spend:write");
  const [status, setStatus] = useState<RecStatus | "">("");
  const [rule, setRule] = useState<RecRule | "">("");
  const [confidence, setConfidence] = useState<Confidence | "">("");
  const query = new URLSearchParams();
  if (status) query.set("status", status);
  if (rule) query.set("rule", rule);
  if (confidence) query.set("confidence", confidence);
  const qs = query.toString();
  const recs = useQuery({
    queryKey: ["optimize", "recommendations", qs],
    queryFn: ({ signal }) =>
      api<RecommendationsData>(`/api/v1/recommendations${qs ? `?${qs}` : ""}`, { signal }),
    placeholderData: keepPreviousData,
  });

  if (recs.isPending) return <Skeleton className="h-48 w-full" />;
  if (recs.isError && !recs.data)
    return <ErrorNote error={recs.error} onRetry={() => void recs.refetch()} />;
  const data = recs.data;
  if (!data) return null;
  const t = data.totals;
  const filtered = !!(status || rule || confidence);

  return (
    <div className="flex flex-col gap-6">
      <dl className="grid grid-cols-2 gap-4 border-y border-line py-4 sm:grid-cols-4">
        <div>
          <dt className="flex items-center gap-2 text-sm text-muted">
            Open savings a month <EvidenceChip evidence="estimated" />
          </dt>
          <dd className="num mt-1 text-2xl font-semibold">{formatAmount(t.open_savings)}</dd>
          <dd className="mt-1 text-xs text-muted">High and medium confidence</dd>
          {t.open_savings_low !== "0.00" && (
            <dd className="mt-1 text-xs text-muted">
              Plus {formatAmount(t.open_savings_low)} in low-confidence candidates
            </dd>
          )}
          {t.unpriced > 0 && (
            <dd className="mt-1 text-xs text-muted">
              Plus {t.unpriced} with no estimate (a price is missing)
            </dd>
          )}
        </div>
        <div>
          <dt className="text-sm text-muted">Open recommendations</dt>
          <dd className="num mt-1 text-2xl font-semibold">{t.open_count}</dd>
        </div>
        <div>
          <dt className="flex items-center gap-2 text-sm text-muted">
            Accepted a month <EvidenceChip evidence="estimated" />
          </dt>
          <dd className="num mt-1 text-2xl font-semibold">{formatAmount(t.accepted_savings)}</dd>
        </div>
        <div>
          <dt className="text-sm text-muted">Realized a month, measured</dt>
          <dd className="num mt-1 text-2xl font-semibold">{formatAmount(t.realized_savings)}</dd>
        </div>
      </dl>

      <div className="flex flex-wrap items-end gap-3">
        <Select
          label="Status"
          value={status}
          onChange={(e) => setStatus(e.target.value as RecStatus | "")}
        >
          <option value="">All</option>
          {(Object.keys(STATUS) as RecStatus[]).map((s) => (
            <option key={s} value={s}>
              {STATUS[s].label}
            </option>
          ))}
        </Select>
        <Select label="Rule" value={rule} onChange={(e) => setRule(e.target.value as RecRule | "")}>
          <option value="">All rules</option>
          {(Object.keys(RULES) as RecRule[]).map((r) => (
            <option key={r} value={r}>
              {RULES[r]}
            </option>
          ))}
        </Select>
        <Select
          label="Confidence"
          value={confidence}
          onChange={(e) => setConfidence(e.target.value as Confidence | "")}
        >
          <option value="">Any</option>
          {(Object.keys(CONFIDENCE) as Confidence[]).map((c) => (
            <option key={c} value={c}>
              {CONFIDENCE[c]}
            </option>
          ))}
        </Select>
        <p className="pb-2 text-xs text-muted">
          Usage figures cover {formatRange(data.window_start, data.window_end)}.
        </p>
      </div>

      {data.items.length === 0 ? (
        <Empty title={filtered ? "Nothing matches these filters" : "No recommendations"}>
          {filtered
            ? "Change or clear the filters."
            : "No rule found anything to act on. Rules need connected seat tools, subscriptions linked to them, usage by API key, prices for models, or budgets."}
        </Empty>
      ) : (
        <ol className="flex flex-col gap-4">
          {data.items.map((r) => (
            <li key={r.id}>
              <RecCard rec={r} canWrite={canWrite} />
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

function RecCard({ rec, canWrite }: { rec: Recommendation; canWrite: boolean }) {
  const qc = useQueryClient();
  const [reason, setReason] = useState<string | null>(null);
  const act = useMutation({
    mutationFn: (body: { action: RecAction; reason?: string }) =>
      api<Recommendation>(`/api/v1/recommendations/${rec.id}/actions`, {
        method: "POST",
        body,
      }),
    onSuccess: () => {
      setReason(null);
      void qc.invalidateQueries({ queryKey: ["optimize", "recommendations"] });
    },
  });
  const s = STATUS[rec.status];
  const titleId = `rec-${rec.id}`;

  return (
    <article
      aria-labelledby={titleId}
      className={`flex flex-col gap-3 border border-line p-4 ${rec.still_applies ? "" : "opacity-80"}`}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 flex-col gap-1.5">
          <h3 id={titleId} className="font-medium">
            {rec.title}
          </h3>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted">
            <StatusChip status={s.status} label={s.label} />
            <span>{rec.rule_label}</span>
            <span>{KIND[rec.kind]}</span>
            <span>Confidence: {CONFIDENCE[rec.confidence]}</span>
            {!rec.still_applies && rec.status === "open" && (
              <span className="text-fg">No longer applies to your data</span>
            )}
          </div>
        </div>
        {rec.kind === "savings" && (
          <div className="text-right">
            {rec.est_monthly_savings ? (
              <p className="flex items-center justify-end gap-2">
                <span className="num text-xl font-semibold">
                  {formatAmount(rec.est_monthly_savings)}
                </span>
                <span className="text-sm text-muted">a month</span>
                <EvidenceChip evidence="estimated" method={rec.formula} />
              </p>
            ) : (
              <p className="text-sm text-muted">No estimate: a price is missing</p>
            )}
          </div>
        )}
      </div>

      <details className="group border border-dashed border-line">
        <summary className="est-hatch cursor-pointer px-3 py-2 text-sm font-medium">
          How this is worked out
        </summary>
        <div className="flex flex-col gap-4 px-3 py-3">
          <p className="text-sm">
            <span className="text-muted">Formula: </span>
            <code className="font-mono text-[0.8125rem]">{rec.formula}</code>
          </p>
          <Table head={["Input", "Value", "Source"]} caption="Inputs and their sources">
            {rec.assumptions.map((a) => (
              <tr key={a.name}>
                <td className={cell}>{a.name}</td>
                <td className={`${cell} num text-right`}>{a.value}</td>
                <td className={`${cell} text-muted`}>{a.source}</td>
              </tr>
            ))}
          </Table>
          {(rec.evidence.length > 0 || rec.evidence_hidden > 0) && (
            <div className="flex flex-col gap-1.5">
              <p className="text-sm font-medium">Evidence</p>
              {rec.evidence.length > 0 && (
                <ul className="max-h-56 overflow-y-auto text-sm">
                  {rec.evidence.map((e) => (
                    <li
                      key={`${e.label}-${e.detail}`}
                      className="flex flex-wrap justify-between gap-x-4 border-b border-line/60 py-1.5"
                    >
                      <span>{e.label}</span>
                      <span className="text-muted">{e.detail}</span>
                    </li>
                  ))}
                </ul>
              )}
              {rec.evidence_hidden > 0 && (
                <p className="text-sm text-muted">
                  {rec.evidence_hidden} people are listed for roles that can see members.
                </p>
              )}
            </div>
          )}
        </div>
      </details>

      {rec.trackable && rec.baseline_monthly_cost !== null && (
        <p className="text-sm text-muted">
          {rec.rule === "unused_seats"
            ? "Monthly cost of the linked subscriptions"
            : "This project's monthly cost with the provider, all models (volume changes count too)"}
          : {formatAmount(rec.baseline_monthly_cost)} when first seen
          {rec.current_monthly_cost !== null && `, ${formatAmount(rec.current_monthly_cost)} now`}.
          Measured; this is how a realized saving is worked out.
        </p>
      )}

      {(rec.decided_by || rec.reason || rec.realized_monthly_savings) && (
        <p className="text-sm">
          {rec.decided_by && (
            <span className="text-muted">
              {s.label} by {rec.decided_by} on {date(rec.decided_at)}.{" "}
            </span>
          )}
          {rec.reason && <span>Reason: {rec.reason}. </span>}
          {rec.status === "realized" &&
            (rec.realized_monthly_savings ? (
              <span>Realized {formatAmount(rec.realized_monthly_savings)} a month, measured.</span>
            ) : (
              <span className="text-muted">Cairn's data cannot measure this saving.</span>
            ))}
        </p>
      )}

      {canWrite && (
        <div className="flex flex-col gap-2">
          {reason !== null ? (
            <form
              className="flex flex-wrap items-end gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                act.mutate({ action: "dismiss", reason });
              }}
            >
              <div className="min-w-64 flex-1">
                <TextInput
                  label="Why dismiss it?"
                  value={reason}
                  required
                  maxLength={500}
                  onChange={(e) => setReason(e.target.value)}
                />
              </div>
              <Button type="submit" size="sm" disabled={!reason.trim() || act.isPending}>
                Dismiss
              </Button>
              <Button type="button" size="sm" variant="ghost" onClick={() => setReason(null)}>
                Cancel
              </Button>
            </form>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              {rec.status === "open" && (
                <Button
                  size="sm"
                  variant="primary"
                  disabled={act.isPending}
                  onClick={() => act.mutate({ action: "accept" })}
                >
                  Mark accepted
                </Button>
              )}
              {rec.status === "accepted" && (
                <Button
                  size="sm"
                  disabled={act.isPending}
                  onClick={() => act.mutate({ action: "mark_realized" })}
                >
                  Mark realized
                </Button>
              )}
              {(rec.status === "open" || rec.status === "accepted") && (
                <Button size="sm" variant="secondary" onClick={() => setReason("")}>
                  Dismiss…
                </Button>
              )}
              {rec.status !== "open" && (
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={act.isPending}
                  onClick={() => act.mutate({ action: "reopen" })}
                >
                  Reopen
                </Button>
              )}
              <span className="text-xs text-muted">
                Records a decision only. Cairn will not change anything at a provider.
              </span>
            </div>
          )}
          {act.isError && <ErrorNote error={act.error} />}
        </div>
      )}
    </article>
  );
}
