/** The AI app registry: a decision per app, linked to the data that shows it in use. */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { EvidenceChip, StatusChip, type Status } from "../../../components/chips.tsx";
import { Empty, ErrorNote, Skeleton } from "../../../components/states.tsx";
import { Button, Section, Select, Table, TextInput, cell } from "../../../components/ui.tsx";
import {
  api,
  type AiApp,
  type AppCategory,
  type AppRegistry,
  type AppSource,
  type AppStatus,
  type Team,
} from "../../../lib/api.ts";
import { formatRange } from "../../../lib/dateRange.ts";
import { formatAmount } from "../../../lib/money.ts";
import { can } from "../../../lib/permissions.ts";
import { useSession } from "../../../lib/sessionContext.ts";
import { useDateRange } from "../../../lib/useDateRange.ts";

const STATUS: Record<AppStatus, { status: Status; label: string }> = {
  approved: { status: "good", label: "Approved" },
  under_review: { status: "warning", label: "Under review" },
  not_approved: { status: "critical", label: "Not approved" },
  retired: { status: "paused", label: "Retired" },
};
const CATEGORY: Record<AppCategory, string> = {
  coding_assistant: "Coding assistant",
  chat_assistant: "Chat assistant",
  model_api: "Model API",
  agent_platform: "Agent platform",
  other: "Other",
};

type Draft = {
  id?: string;
  name: string;
  vendor: string;
  category: AppCategory;
  status: AppStatus;
  owner_team_id: string;
  review_by: string;
  url: string;
  notes: string;
  decision_note: string;
  sources: string[]; // "kind:ref"
};
const EMPTY: Draft = {
  name: "",
  vendor: "",
  category: "other",
  status: "under_review",
  owner_team_id: "",
  review_by: "",
  url: "",
  notes: "",
  decision_note: "",
  sources: [],
};
const key = (s: Pick<AppSource, "kind" | "ref">) => `${s.kind}:${s.ref}`;
const money = (v: string | null) => (v === null ? "—" : formatAmount(v));

function fromApp(a: AiApp): Draft {
  return {
    id: a.id,
    name: a.name,
    vendor: a.vendor,
    category: a.category,
    status: a.status,
    owner_team_id: a.owner_team_id ?? "",
    review_by: a.review_by ?? "",
    url: a.url ?? "",
    notes: a.notes ?? "",
    decision_note: a.decision_note ?? "",
    sources: a.sources.map(key),
  };
}

function suggestion(s: AppSource): Draft {
  const name = s.label.replace(/^(Subscription|API usage): /, "").split(" · ")[0] ?? s.label;
  return { ...EMPTY, name, vendor: name, sources: [key(s)] };
}

export function Apps() {
  const { range } = useDateRange();
  const session = useSession();
  const canWrite = can(session.currentOrg?.role, "apps:write");
  const [draft, setDraft] = useState<Draft | null>(null);
  const qc = useQueryClient();
  const registry = useQuery({
    queryKey: ["control", "apps", range.start, range.end],
    queryFn: ({ signal }) =>
      api<AppRegistry>(`/api/v1/applications?start=${range.start}&end=${range.end}`, { signal }),
    placeholderData: keepPreviousData,
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/api/v1/applications/${id}`, { method: "DELETE" }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["control"] }),
  });

  if (registry.isPending) return <Skeleton className="h-48 w-full" />;
  if (registry.isError && !registry.data)
    return <ErrorNote error={registry.error} onRetry={() => void registry.refetch()} />;
  const data = registry.data;
  if (!data) return null;
  const period = formatRange(data.start, data.end);

  return (
    <div className="flex flex-col gap-8">
      <dl className="grid grid-cols-2 gap-4 border-y border-line py-4 sm:grid-cols-5">
        {(Object.keys(STATUS) as AppStatus[]).map((s) => (
          <div key={s}>
            <dt>
              <StatusChip status={STATUS[s].status} label={STATUS[s].label} />
            </dt>
            <dd className="mt-1 text-2xl font-semibold">{data.counts[s]}</dd>
          </div>
        ))}
        <div>
          <dt className="text-sm text-muted">Not in the registry</dt>
          <dd className="mt-1 text-2xl font-semibold">{data.counts.unregistered}</dd>
        </div>
      </dl>

      {draft && (
        <AppForm draft={draft} registry={data} onDone={() => setDraft(null)} onChange={setDraft} />
      )}

      {data.unregistered.length > 0 && (
        <Section title="In your data, not in the registry">
          <p className="text-sm text-muted">
            Connected integrations and subscriptions that no app in the registry covers yet. Spend
            is for {period}.
          </p>
          <Table head={["Source", "Spend", ""]} caption="Sources not in the registry">
            {data.unregistered.map((s) => (
              <tr key={key(s)}>
                <td className={cell}>{s.label}</td>
                <td className={`${cell} num text-right`}>{money(s.spend)}</td>
                <td className={`${cell} text-right`}>
                  {canWrite && (
                    <Button size="sm" onClick={() => setDraft(suggestion(s))}>
                      Add to registry
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </Table>
        </Section>
      )}

      <Section
        title="Registry"
        aside={
          canWrite && !draft ? (
            <Button variant="primary" onClick={() => setDraft(EMPTY)}>
              Add app
            </Button>
          ) : undefined
        }
      >
        {data.apps.length === 0 ? (
          <Empty title="No apps in the registry yet">
            Record which AI apps are approved, under review or not approved, and link each to the
            integrations and subscriptions that show it in use.
          </Empty>
        ) : (
          <Table
            head={["App", "Status", "Owner", "Linked data", `Spend, ${period}`, "Decision", ""]}
            caption="AI app registry"
          >
            {data.apps.map((a) => (
              <tr key={a.id}>
                <td className={cell}>
                  <span className="flex flex-wrap items-center gap-2 font-medium">
                    {a.name}
                    {a.demo && <EvidenceChip evidence="demo" />}
                  </span>
                  <p className="text-xs text-muted">
                    {a.vendor} · {CATEGORY[a.category]}
                  </p>
                </td>
                <td className={cell}>
                  <StatusChip status={STATUS[a.status].status} label={STATUS[a.status].label} />
                  {a.review_overdue && (
                    <p className="text-xs text-serious">Review was due {a.review_by}</p>
                  )}
                </td>
                <td className={cell}>{a.owner_team ?? "—"}</td>
                <td className={`${cell} text-xs`}>
                  {a.sources.length ? a.sources.map((s) => <p key={key(s)}>{s.label}</p>) : "—"}
                </td>
                <td className={`${cell} num text-right`}>{money(a.spend)}</td>
                <td className={`${cell} text-xs text-muted`}>
                  {a.decision_note && <p className="text-fg">{a.decision_note}</p>}
                  {a.decided_by && (
                    <p>
                      {a.decided_by}
                      {a.decided_at ? `, ${a.decided_at.slice(0, 10)}` : ""}
                    </p>
                  )}
                </td>
                <td className={`${cell} text-right whitespace-nowrap`}>
                  {canWrite && !a.demo && (
                    <>
                      <Button size="sm" variant="ghost" onClick={() => setDraft(fromApp(a))}>
                        Edit
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={remove.isPending}
                        onClick={() => {
                          if (window.confirm(`Remove ${a.name} from the registry?`))
                            remove.mutate(a.id);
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
        )}
        <ErrorNote error={remove.error} />
      </Section>
    </div>
  );
}

function AppForm({
  draft,
  registry,
  onChange,
  onDone,
}: {
  draft: Draft;
  registry: AppRegistry;
  onChange: (d: Draft) => void;
  onDone: () => void;
}) {
  const qc = useQueryClient();
  const teams = useQuery({ queryKey: ["teams"], queryFn: () => api<Team[]>("/api/v1/teams") });
  const own = registry.apps.find((a) => a.id === draft.id)?.sources ?? [];
  const options = [...own, ...registry.unregistered];
  const save = useMutation({
    mutationFn: () => {
      const body = {
        name: draft.name.trim(),
        vendor: draft.vendor.trim(),
        category: draft.category,
        status: draft.status,
        owner_team_id: draft.owner_team_id || null,
        review_by: draft.review_by || null,
        url: draft.url.trim() || null,
        notes: draft.notes.trim() || null,
        decision_note: draft.decision_note.trim() || null,
        sources: draft.sources.map((s) => {
          const i = s.indexOf(":");
          return { kind: s.slice(0, i), ref: s.slice(i + 1) };
        }),
      };
      return draft.id
        ? api<AiApp>(`/api/v1/applications/${draft.id}`, { method: "PUT", body })
        : api<AiApp>("/api/v1/applications", { method: "POST", body });
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["control"] });
      onDone();
    },
  });
  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => onChange({ ...draft, [k]: v });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };
  return (
    <Section title={draft.id ? `Edit ${draft.name}` : "Add an app"}>
      <form
        className="grid grid-cols-1 gap-4 border border-line p-4 sm:grid-cols-3"
        onSubmit={submit}
      >
        <TextInput
          label="Name"
          required
          maxLength={120}
          value={draft.name}
          onChange={(e) => set("name", e.target.value)}
        />
        <TextInput
          label="Vendor"
          required
          maxLength={120}
          value={draft.vendor}
          onChange={(e) => set("vendor", e.target.value)}
        />
        <Select
          label="Category"
          value={draft.category}
          onChange={(e) => set("category", e.target.value as AppCategory)}
        >
          {Object.entries(CATEGORY).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </Select>
        <Select
          label="Status"
          value={draft.status}
          onChange={(e) => set("status", e.target.value as AppStatus)}
        >
          {Object.entries(STATUS).map(([k, v]) => (
            <option key={k} value={k}>
              {v.label}
            </option>
          ))}
        </Select>
        <Select
          label="Owner team"
          value={draft.owner_team_id}
          onChange={(e) => set("owner_team_id", e.target.value)}
        >
          <option value="">No owner</option>
          {(teams.data ?? []).map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
            </option>
          ))}
        </Select>
        <TextInput
          label="Review by"
          type="date"
          hint="Shown as overdue while still under review"
          value={draft.review_by}
          onChange={(e) => set("review_by", e.target.value)}
        />
        <TextInput
          label="Decision note"
          maxLength={500}
          hint="Why it was approved or not"
          value={draft.decision_note}
          onChange={(e) => set("decision_note", e.target.value)}
        />
        <TextInput
          label="Website (optional)"
          type="url"
          value={draft.url}
          onChange={(e) => set("url", e.target.value)}
        />
        <TextInput
          label="Notes (optional)"
          maxLength={1000}
          value={draft.notes}
          onChange={(e) => set("notes", e.target.value)}
        />
        <fieldset className="flex flex-col gap-2 text-sm sm:col-span-3">
          <legend className="mb-1 text-muted">Linked data</legend>
          {options.length === 0 ? (
            <p className="text-muted">
              Every integration and subscription already belongs to an app.
            </p>
          ) : (
            options.map((s) => (
              <label key={key(s)} className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={draft.sources.includes(key(s))}
                  onChange={(e) =>
                    set(
                      "sources",
                      e.target.checked
                        ? [...draft.sources, key(s)]
                        : draft.sources.filter((x) => x !== key(s)),
                    )
                  }
                />
                {s.label}
              </label>
            ))
          )}
        </fieldset>
        <div className="flex gap-2 sm:col-span-3">
          <Button type="submit" variant="primary" disabled={save.isPending}>
            {save.isPending ? "Saving…" : draft.id ? "Save app" : "Add app"}
          </Button>
          <Button onClick={onDone}>Cancel</Button>
        </div>
        <div className="sm:col-span-3">
          <ErrorNote error={save.error} />
        </div>
      </form>
    </Section>
  );
}
