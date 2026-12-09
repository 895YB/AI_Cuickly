/** Rule thresholds for Optimization. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { ErrorNote, Skeleton } from "../../../components/states.tsx";
import { Button, TextInput } from "../../../components/ui.tsx";
import { api, type OptimizeSettings } from "../../../lib/api.ts";
import { can } from "../../../lib/permissions.ts";
import { useSession } from "../../../lib/sessionContext.ts";

export function Settings() {
  const settings = useQuery({
    queryKey: ["optimize", "settings"],
    queryFn: ({ signal }) => api<OptimizeSettings>("/api/v1/optimization/settings", { signal }),
  });
  if (settings.isPending) return <Skeleton className="h-48 w-full" />;
  if (settings.isError)
    return <ErrorNote error={settings.error} onRetry={() => void settings.refetch()} />;
  return <SettingsForm initial={settings.data} />;
}

function SettingsForm({ initial }: { initial: OptimizeSettings }) {
  const session = useSession();
  const canWrite = can(session.currentOrg?.role, "spend:write");
  const qc = useQueryClient();
  const [draft, setDraft] = useState({
    unused_seat_days: String(initial.unused_seat_days),
    idle_key_days: String(initial.idle_key_days),
    model_mix_min_usd: initial.model_mix_min_usd,
    model_mix_min_pct: String(initial.model_mix_min_pct),
  });
  const save = useMutation({
    mutationFn: () =>
      api<OptimizeSettings>("/api/v1/optimization/settings", {
        method: "PUT",
        body: {
          unused_seat_days: Number(draft.unused_seat_days),
          idle_key_days: Number(draft.idle_key_days),
          model_mix_min_usd: draft.model_mix_min_usd,
          model_mix_min_pct: Number(draft.model_mix_min_pct),
        },
      }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["optimize"] }),
  });
  const set = (k: keyof typeof draft) => (e: { target: { value: string } }) =>
    setDraft({ ...draft, [k]: e.target.value });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };

  return (
    <form onSubmit={submit} className="flex max-w-2xl flex-col gap-4">
      <fieldset disabled={!canWrite} className="grid gap-4 sm:grid-cols-2">
        <TextInput
          label="A seat is unused after (days)"
          type="number"
          min={7}
          max={365}
          value={draft.unused_seat_days}
          onChange={set("unused_seat_days")}
        />
        <TextInput
          label="An API key is idle after (days)"
          type="number"
          min={7}
          max={365}
          value={draft.idle_key_days}
          onChange={set("idle_key_days")}
        />
        <TextInput
          label="Model candidates: minimum spend a month (USD)"
          inputMode="decimal"
          pattern="\d+(\.\d{1,2})?"
          value={draft.model_mix_min_usd}
          onChange={set("model_mix_min_usd")}
        />
        <TextInput
          label="Model candidates: minimum saving (%)"
          type="number"
          min={5}
          max={95}
          value={draft.model_mix_min_pct}
          onChange={set("model_mix_min_pct")}
        />
      </fieldset>
      {canWrite ? (
        <div className="flex items-center gap-3">
          <Button type="submit" variant="primary" disabled={save.isPending}>
            Save settings
          </Button>
          {save.isSuccess && (
            <span className="text-sm text-muted">Saved. Changes are audited.</span>
          )}
        </div>
      ) : (
        <p className="text-sm text-muted">Owners, admins and finance members can change these.</p>
      )}
      {save.isError && <ErrorNote error={save.error} />}
    </form>
  );
}
