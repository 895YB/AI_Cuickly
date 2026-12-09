/** Alert rules: which alerts fire, and which roles are emailed. Every alert also shows
 * under the header bell. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Chip } from "../../../components/chips.tsx";
import { ErrorNote, Skeleton } from "../../../components/states.tsx";
import { Button } from "../../../components/ui.tsx";
import { api, type AlertRuleItem, type RuleRole } from "../../../lib/api.ts";
import { can } from "../../../lib/permissions.ts";
import { useSession } from "../../../lib/sessionContext.ts";

const ROLE: Record<RuleRole, string> = {
  owner: "Owners",
  admin: "Admins",
  finance: "Finance",
  team_lead: "Team leads (their teams' budgets only)",
};

export function AlertRules() {
  const session = useSession();
  const canWrite = can(session.currentOrg?.role, "spend:write");
  const rules = useQuery({
    queryKey: ["control", "rules"],
    queryFn: ({ signal }) => api<AlertRuleItem[]>("/api/v1/alert-rules", { signal }),
  });
  if (rules.isPending) return <Skeleton className="h-48 w-full" />;
  if (rules.isError) return <ErrorNote error={rules.error} onRetry={() => void rules.refetch()} />;
  return (
    <div className="flex flex-col gap-4">
      <p className="max-w-3xl text-sm text-muted">
        Rules are checked after every sync. Each alert fires once and appears under the bell in the
        header; email goes to the roles chosen here. Slack and other channels are not available yet.
      </p>
      <ul className="flex flex-col divide-y divide-line border-y border-line">
        {rules.data.map((r) => (
          <RuleRow key={r.kind} rule={r} canWrite={canWrite} />
        ))}
      </ul>
    </div>
  );
}

function RuleRow({ rule, canWrite }: { rule: AlertRuleItem; canWrite: boolean }) {
  const qc = useQueryClient();
  const [f, setF] = useState({ enabled: rule.enabled, email: rule.email, roles: rule.roles });
  const dirty =
    f.enabled !== rule.enabled ||
    f.email !== rule.email ||
    [...f.roles].sort().join() !== [...rule.roles].sort().join();
  const save = useMutation({
    mutationFn: () =>
      api<AlertRuleItem>(`/api/v1/alert-rules/${rule.kind}`, { method: "PUT", body: f }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["control", "rules"] }),
  });
  const id = `rule-${rule.kind}`;
  return (
    <li className="grid grid-cols-1 gap-3 py-4 md:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
      <div>
        <p id={id} className="flex items-center gap-2 text-sm font-medium">
          {rule.label}
          {!rule.enabled && <Chip>Off</Chip>}
        </p>
        <p className="mt-1 text-sm text-muted">{rule.description}</p>
      </div>
      <fieldset aria-labelledby={id} disabled={!canWrite} className="flex flex-col gap-2 text-sm">
        <div className="flex flex-wrap gap-x-6 gap-y-2">
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={f.enabled}
              onChange={(e) => setF({ ...f, enabled: e.target.checked })}
            />
            Raise this alert
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={f.email}
              disabled={!f.enabled}
              onChange={(e) => setF({ ...f, email: e.target.checked })}
            />
            Email
          </label>
        </div>
        {f.enabled && f.email && (
          <div className="flex flex-wrap gap-x-5 gap-y-2">
            {rule.allowed_roles.map((role) => (
              <label key={role} className="flex items-center gap-2 text-muted">
                <input
                  type="checkbox"
                  checked={f.roles.includes(role)}
                  onChange={(e) =>
                    setF({
                      ...f,
                      roles: e.target.checked
                        ? [...f.roles, role]
                        : f.roles.filter((x) => x !== role),
                    })
                  }
                />
                {ROLE[role]}
              </label>
            ))}
          </div>
        )}
        {canWrite && dirty && (
          <div>
            <Button
              size="sm"
              variant="primary"
              onClick={() => save.mutate()}
              disabled={save.isPending}
            >
              {save.isPending ? "Saving…" : `Save ${rule.label.toLowerCase()}`}
            </Button>
          </div>
        )}
        <ErrorNote error={save.error} />
      </fieldset>
    </li>
  );
}
