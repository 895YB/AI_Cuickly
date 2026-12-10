/** The price catalog: list prices the customer enters, each with its source and date. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Empty, ErrorNote, Skeleton } from "../../../components/states.tsx";
import { Button, Section, Table, TextInput, cell } from "../../../components/ui.tsx";
import { api, type ModelPrice } from "../../../lib/api.ts";
import { can } from "../../../lib/permissions.ts";
import { useSession } from "../../../lib/sessionContext.ts";

type Draft = {
  id?: string;
  provider: string;
  model: string;
  family: string;
  input_per_m: string;
  output_per_m: string;
  cache_read_per_m: string;
  cache_write_per_m: string;
  source_url: string;
  checked_on: string;
};
const today = () => new Date().toISOString().slice(0, 10);
const EMPTY = (): Draft => ({
  provider: "openai",
  model: "",
  family: "",
  input_per_m: "",
  output_per_m: "",
  cache_read_per_m: "",
  cache_write_per_m: "",
  source_url: "",
  checked_on: today(),
});
const plain = (v: string | null) => (v ? v.replace(/[$,]/g, "") : "");

function fromPrice(p: ModelPrice): Draft {
  return {
    id: p.id,
    provider: p.provider,
    model: p.model,
    family: p.family ?? "",
    input_per_m: plain(p.input_per_m),
    output_per_m: plain(p.output_per_m),
    cache_read_per_m: plain(p.cache_read_per_m),
    cache_write_per_m: plain(p.cache_write_per_m),
    source_url: p.source_url,
    checked_on: p.checked_on,
  };
}

export function Prices() {
  const session = useSession();
  const canWrite = can(session.currentOrg?.role, "spend:write");
  const [draft, setDraft] = useState<Draft | null>(null);
  const qc = useQueryClient();
  const prices = useQuery({
    queryKey: ["optimize", "prices"],
    queryFn: ({ signal }) => api<ModelPrice[]>("/api/v1/model-prices", { signal }),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/api/v1/model-prices/${id}`, { method: "DELETE" }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["optimize"] }),
  });

  if (prices.isPending) return <Skeleton className="h-48 w-full" />;
  if (prices.isError)
    return <ErrorNote error={prices.error} onRetry={() => void prices.refetch()} />;

  return (
    <div className="flex flex-col gap-6">
      <p className="max-w-3xl text-sm text-muted">
        Cairn ships no prices, because published prices change. Enter the list price for the models
        you use or might switch to, in USD per 1M tokens, with the page you took it from and the
        date you checked it. Cheaper-model candidates use these prices; without them they fall back
        to your measured cost and are marked low confidence.
      </p>
      {canWrite && !draft && (
        <div>
          <Button variant="primary" onClick={() => setDraft(EMPTY())}>
            Add a price
          </Button>
        </div>
      )}
      {draft && <PriceForm draft={draft} onChange={setDraft} onDone={() => setDraft(null)} />}
      {prices.data.length === 0 ? (
        <Empty title="No prices entered">
          {canWrite
            ? "Add the models you use and the ones you are considering."
            : "Owners, admins and finance members can add prices."}
        </Empty>
      ) : (
        <Table
          head={[
            "Model",
            "Input",
            "Output",
            "Cache read",
            "Cache write",
            "Source",
            ...(canWrite ? [""] : []),
          ]}
          caption="Price catalog, USD per 1M tokens"
        >
          {prices.data.map((p) => (
            <tr key={p.id}>
              <td className={cell}>
                <span className="font-medium">{p.model}</span>
                <span className="block text-xs text-muted">
                  {p.provider_label}
                  {p.family ? ` · family ${p.family}` : ""}
                </span>
              </td>
              <td className={`${cell} num text-right`}>{p.input_per_m}</td>
              <td className={`${cell} num text-right`}>{p.output_per_m}</td>
              <td className={`${cell} num text-right`}>{p.cache_read_per_m ?? "—"}</td>
              <td className={`${cell} num text-right`}>{p.cache_write_per_m ?? "—"}</td>
              <td className={cell}>
                <a
                  href={p.source_url}
                  target="_blank"
                  rel="noreferrer noopener"
                  className="text-sm text-accent-text underline"
                >
                  Checked {p.checked_on}
                </a>
                {p.age_days > 90 && (
                  <span className="block text-xs text-warning">{p.age_days} days ago</span>
                )}
                {p.updated_by && (
                  <span className="block text-xs text-muted">by {p.updated_by}</span>
                )}
              </td>
              {canWrite && (
                <td className={`${cell} whitespace-nowrap text-right`}>
                  <Button size="sm" variant="ghost" onClick={() => setDraft(fromPrice(p))}>
                    Edit
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    disabled={remove.isPending}
                    onClick={() => remove.mutate(p.id)}
                  >
                    Delete
                  </Button>
                </td>
              )}
            </tr>
          ))}
        </Table>
      )}
      {remove.isError && <ErrorNote error={remove.error} />}
    </div>
  );
}

function PriceForm({
  draft,
  onChange,
  onDone,
}: {
  draft: Draft;
  onChange: (d: Draft) => void;
  onDone: () => void;
}) {
  const qc = useQueryClient();
  const set = (k: keyof Draft) => (e: { target: { value: string } }) =>
    onChange({ ...draft, [k]: e.target.value });
  const save = useMutation({
    mutationFn: () => {
      const body = {
        provider: draft.provider.trim().toLowerCase(),
        model: draft.model.trim(),
        family: draft.family.trim() || null,
        input_per_m: draft.input_per_m,
        output_per_m: draft.output_per_m,
        cache_read_per_m: draft.cache_read_per_m || null,
        cache_write_per_m: draft.cache_write_per_m || null,
        source_url: draft.source_url.trim(),
        checked_on: draft.checked_on,
      };
      return draft.id
        ? api<ModelPrice>(`/api/v1/model-prices/${draft.id}`, { method: "PUT", body })
        : api<ModelPrice>("/api/v1/model-prices", { method: "POST", body });
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["optimize"] });
      onDone();
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };
  const money = { inputMode: "decimal" as const, pattern: "\\d+(\\.\\d{1,4})?" };

  return (
    <Section title={draft.id ? `Edit ${draft.model}` : "Add a price"}>
      <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <TextInput
          label="Provider"
          hint="As Cairn names it: openai, anthropic…"
          value={draft.provider}
          required
          pattern="[a-z0-9_]+"
          onChange={set("provider")}
        />
        <TextInput label="Model" value={draft.model} required onChange={set("model")} />
        <TextInput
          label="Family (optional)"
          hint="Candidates stay within a family"
          value={draft.family}
          onChange={set("family")}
        />
        <TextInput
          label="Date checked"
          type="date"
          max={today()}
          value={draft.checked_on}
          required
          onChange={set("checked_on")}
        />
        <TextInput
          label="Input, USD per 1M"
          value={draft.input_per_m}
          required
          {...money}
          onChange={set("input_per_m")}
        />
        <TextInput
          label="Output, USD per 1M"
          value={draft.output_per_m}
          required
          {...money}
          onChange={set("output_per_m")}
        />
        <TextInput
          label="Cache read (optional)"
          value={draft.cache_read_per_m}
          {...money}
          onChange={set("cache_read_per_m")}
        />
        <TextInput
          label="Cache write (optional)"
          value={draft.cache_write_per_m}
          {...money}
          onChange={set("cache_write_per_m")}
        />
        <div className="sm:col-span-2 lg:col-span-4">
          <TextInput
            label="Source page (https)"
            type="url"
            placeholder="https://"
            value={draft.source_url}
            required
            onChange={set("source_url")}
          />
        </div>
        <div className="flex gap-2 sm:col-span-2 lg:col-span-4">
          <Button type="submit" variant="primary" disabled={save.isPending}>
            Save price
          </Button>
          <Button type="button" variant="ghost" onClick={onDone}>
            Cancel
          </Button>
        </div>
        {save.isError && (
          <div className="sm:col-span-2 lg:col-span-4">
            <ErrorNote error={save.error} />
          </div>
        )}
      </form>
    </Section>
  );
}
