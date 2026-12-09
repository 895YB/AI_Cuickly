import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { NavLink, Outlet, useSearchParams } from "react-router";
import { EvidenceChip } from "../../components/chips.tsx";
import { ErrorNote, Loading } from "../../components/states.tsx";
import { Button, PageHeader, Section, Table, TextInput, cell } from "../../components/ui.tsx";
import { ROLE_LABELS, api, type Membership, type Role } from "../../lib/api.ts";
import { rangeSearch } from "../../lib/dateRange.ts";
import { can } from "../../lib/permissions.ts";
import { useSession } from "../../lib/sessionContext.ts";

export function SettingsLayout() {
  const role = useSession().currentOrg?.role;
  const [params] = useSearchParams();
  const keep = rangeSearch(params);
  const tabs = [
    { to: "organization", label: "Organization", show: true },
    { to: "members", label: "Members", show: can(role, "members:read") },
    { to: "directory", label: "Directory", show: true },
    { to: "audit", label: "Audit log", show: can(role, "audit:read") },
  ].filter((t) => t.show);
  return (
    <div className="flex max-w-5xl flex-col gap-6">
      <nav aria-label="Settings" className="flex gap-1 overflow-x-auto border-b border-line">
        {tabs.map((t) => (
          <NavLink
            key={t.to}
            to={`/app/settings/${t.to}${keep}`}
            className={({ isActive }) =>
              `-mb-px border-b-2 px-3 py-2 text-sm whitespace-nowrap ${isActive ? "border-accent-text text-fg" : "border-transparent text-muted hover:text-fg"}`
            }
          >
            {t.label}
          </NavLink>
        ))}
      </nav>
      <Outlet />
    </div>
  );
}

type RoleInfo = { role: Role; description: string; permissions: string[] };

export function OrganizationSettings() {
  const org = useSession().currentOrg;
  return org ? <OrganizationForm org={org} /> : null;
}

function OrganizationForm({ org }: { org: Membership }) {
  const canWrite = can(org.role, "org:write");
  const queryClient = useQueryClient();
  const [name, setName] = useState(org.org_name);
  const roles = useQuery({ queryKey: ["roles"], queryFn: () => api<RoleInfo[]>("/api/v1/roles") });
  const rename = useMutation({
    mutationFn: () => api("/api/v1/orgs/current", { method: "PATCH", body: { name } }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["me"] }),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    rename.mutate();
  };
  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        title="Organization"
        question="What is this organization called, and what can each role do?"
        chips={org.is_demo ? <EvidenceChip evidence="demo" /> : undefined}
      />
      <Section title="Details">
        {canWrite ? (
          <form onSubmit={submit} className="flex max-w-md items-end gap-3">
            <div className="flex-1">
              <TextInput
                label="Name"
                required
                minLength={2}
                maxLength={120}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </div>
            <Button
              type="submit"
              variant="primary"
              disabled={rename.isPending || name.trim() === org.org_name}
            >
              Save
            </Button>
          </form>
        ) : (
          <p className="text-sm">{org.org_name}</p>
        )}
        {rename.isSuccess && (
          <p role="status" className="text-sm text-muted">
            Saved.
          </p>
        )}
        <ErrorNote error={rename.error} />
        <dl className="grid max-w-md grid-cols-[8rem_1fr] gap-y-1 text-sm">
          <dt className="text-muted">Identifier</dt>
          <dd className="num text-xs leading-5">{org.org_slug}</dd>
          <dt className="text-muted">Your role</dt>
          <dd>{ROLE_LABELS[org.role]}</dd>
          <dt className="text-muted">Currency</dt>
          <dd>USD (all amounts, no conversion)</dd>
        </dl>
      </Section>
      <Section title="Roles">
        <ErrorNote error={roles.error} />
        {roles.isPending ? (
          <Loading />
        ) : (
          <Table head={["Role", "What it can do", "Permissions"]}>
            {roles.data?.map((r) => (
              <tr key={r.role}>
                <td className={cell}>{ROLE_LABELS[r.role]}</td>
                <td className={cell}>{r.description}</td>
                <td className={`${cell} num text-xs text-muted`}>{r.permissions.join(", ")}</td>
              </tr>
            ))}
          </Table>
        )}
      </Section>
    </div>
  );
}
