/** Who can do what: the role matrix, and which teams each team lead sees. */
import { EvidenceChip } from "../../../components/chips.tsx";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Minus } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { ErrorNote, Skeleton } from "../../../components/states.tsx";
import { Button, Section, Table, cell } from "../../../components/ui.tsx";
import { api, type ControlAccess, type TeamRef } from "../../../lib/api.ts";
import { can } from "../../../lib/permissions.ts";
import { useSession } from "../../../lib/sessionContext.ts";

const ROLE_LABEL: Record<string, string> = {
  owner: "Owner",
  admin: "Admin",
  finance: "Finance",
  team_lead: "Team lead",
  viewer: "Viewer",
};
const PERMISSION_LABEL: Record<string, string> = {
  "org:read": "See the organization and its spend",
  "org:write": "Change organization settings",
  "members:read": "See members",
  "members:write": "Invite members and change roles",
  "directory:read": "See departments, teams, people and projects",
  "directory:write": "Edit the directory",
  "audit:read": "Read the audit log",
  "integrations:read": "See integration health",
  "integrations:write": "Connect and manage integrations",
  "spend:write": "Manage budgets, subscriptions, alert rules and ROI assumptions",
  "apps:write": "Approve or reject apps in the registry",
};

export function Access() {
  const session = useSession();
  const canWrite = can(session.currentOrg?.role, "members:write");
  const access = useQuery({
    queryKey: ["control", "access"],
    queryFn: ({ signal }) => api<ControlAccess>("/api/v1/control/access", { signal }),
  });
  if (access.isPending) return <Skeleton className="h-48 w-full" />;
  if (access.isError)
    return <ErrorNote error={access.error} onRetry={() => void access.refetch()} />;
  const data = access.data;
  const permissions = Object.keys(PERMISSION_LABEL);
  return (
    <div className="flex flex-col gap-10">
      <Section
        title="Roles"
        aside={
          <Link className="text-sm text-accent-text underline" to="/app/settings/members">
            Change members' roles
          </Link>
        }
      >
        <Table
          head={["Can", ...data.roles.map((r) => ROLE_LABEL[r.role] ?? r.role)]}
          caption="Role permissions"
        >
          {permissions.map((p) => (
            <tr key={p}>
              <td className={cell}>{PERMISSION_LABEL[p]}</td>
              {data.roles.map((r) => (
                <td key={r.role} className={cell}>
                  {r.permissions.includes(p) ? (
                    <Check aria-label="Yes" className="size-4 text-good" />
                  ) : (
                    <Minus aria-label="No" className="size-4 text-muted" />
                  )}
                </td>
              ))}
            </tr>
          ))}
        </Table>
        <p className="text-xs text-muted">
          Team leads see spend only for the teams assigned to them below, and cannot open the
          organization-wide Visibility and Asset Graph views.
        </p>
      </Section>

      <Section title="Teams each team lead sees">
        {data.team_leads.length === 0 ? (
          <p className="text-sm text-muted">
            No member has the team lead role. Give someone that role in Settings, Members, then
            choose their teams here.
          </p>
        ) : data.teams.length === 0 && !data.team_leads.some((l) => l.demo) ? (
          <p className="text-sm text-muted">
            There are no teams yet. Add teams in Settings, Directory first.
          </p>
        ) : (
          <ul className="flex flex-col divide-y divide-line border-y border-line">
            {data.team_leads.map((lead) => (
              <LeadRow key={lead.user_id} lead={lead} teams={data.teams} canWrite={canWrite} />
            ))}
          </ul>
        )}
      </Section>
    </div>
  );
}

function LeadRow({
  lead,
  teams,
  canWrite,
}: {
  lead: ControlAccess["team_leads"][number];
  teams: TeamRef[];
  canWrite: boolean;
}) {
  const qc = useQueryClient();
  const [chosen, setChosen] = useState<string[]>(lead.teams.map((t) => t.id));
  const dirty =
    [...chosen].sort().join() !==
    lead.teams
      .map((t) => t.id)
      .sort()
      .join();
  const save = useMutation({
    mutationFn: () =>
      api(`/api/v1/control/team-scopes/${lead.user_id}`, {
        method: "PUT",
        body: { team_ids: chosen },
      }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["control", "access"] }),
  });
  const name = lead.name ? `${lead.name} (${lead.email})` : lead.email;
  if (lead.demo)
    return (
      <li className="flex flex-col gap-2 py-4">
        <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
          {name} <EvidenceChip evidence="demo" />
        </p>
        <p className="text-sm text-muted">Sees {lead.teams.map((t) => t.name).join(", ")}</p>
      </li>
    );
  return (
    <li className="flex flex-col gap-2 py-4">
      <p className="text-sm font-medium">{name}</p>
      {lead.teams.length === 0 && !dirty && (
        <p className="text-xs text-serious">No teams yet, so this team lead sees no spend.</p>
      )}
      <fieldset
        aria-label={`Teams for ${lead.email}`}
        disabled={!canWrite}
        className="flex flex-wrap gap-x-5 gap-y-2 text-sm"
      >
        {teams.map((t) => (
          <label key={t.id} className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={chosen.includes(t.id)}
              onChange={(e) =>
                setChosen(e.target.checked ? [...chosen, t.id] : chosen.filter((x) => x !== t.id))
              }
            />
            {t.name}
          </label>
        ))}
      </fieldset>
      {canWrite && dirty && (
        <div>
          <Button
            size="sm"
            variant="primary"
            onClick={() => save.mutate()}
            disabled={save.isPending}
          >
            {save.isPending ? "Saving…" : "Save teams"}
          </Button>
        </div>
      )}
      <ErrorNote error={save.error} />
    </li>
  );
}
