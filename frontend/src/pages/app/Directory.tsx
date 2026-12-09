import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useSearchParams } from "react-router";
import {
  Button,
  Empty,
  ErrorNote,
  Loading,
  PageHeader,
  Select,
  Table,
  TextInput,
  cell,
} from "../../components/ui.tsx";
import {
  api,
  type Department,
  type ImportResult,
  type Person,
  type Project,
  type Team,
} from "../../lib/api.ts";
import { can } from "../../lib/permissions.ts";
import { useSession } from "../../lib/sessionContext.ts";

const TABS = ["people", "teams", "departments", "projects"] as const;
type Tab = (typeof TABS)[number];
const TAB_LABELS: Record<Tab, string> = {
  people: "People",
  teams: "Teams",
  departments: "Departments",
  projects: "Projects",
};

export function Directory() {
  const [params, setParams] = useSearchParams();
  const tab = (TABS as readonly string[]).includes(params.get("tab") ?? "")
    ? (params.get("tab") as Tab)
    : "people";
  const canWrite = can(useSession().currentOrg?.role, "directory:write");
  return (
    <div className="flex max-w-5xl flex-col gap-6">
      <PageHeader
        title="Directory"
        question="Who works where? AI spend is attributed to these people, teams, departments and projects."
      />
      <div
        role="tablist"
        aria-label="Directory sections"
        className="flex gap-1 border-b border-line"
      >
        {TABS.map((t) => (
          <button
            key={t}
            role="tab"
            type="button"
            aria-selected={tab === t}
            onClick={() =>
              setParams((p) => {
                const next = new URLSearchParams(p);
                next.set("tab", t);
                next.delete("q");
                return next;
              })
            }
            className={`-mb-px border-b-2 px-3 py-2 text-sm ${tab === t ? "border-accent-text text-fg" : "border-transparent text-muted hover:text-fg"}`}
          >
            {TAB_LABELS[t]}
          </button>
        ))}
      </div>
      <div role="tabpanel">
        {tab === "people" && <PeopleTab canWrite={canWrite} />}
        {tab === "teams" && <TeamsTab canWrite={canWrite} />}
        {tab === "departments" && <DepartmentsTab canWrite={canWrite} />}
        {tab === "projects" && <ProjectsTab canWrite={canWrite} />}
      </div>
    </div>
  );
}

function useList<T>(key: string, q = "") {
  return useQuery({
    queryKey: [key, q],
    queryFn: () => api<T[]>(`/api/v1/${key}?limit=1000${q ? `&q=${encodeURIComponent(q)}` : ""}`),
  });
}

function useCreate(key: string, extraInvalidate: string[] = []) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: object) => api(`/api/v1/${key}`, { method: "POST", body }),
    onSuccess: () =>
      [key, ...extraInvalidate].forEach(
        (k) => void queryClient.invalidateQueries({ queryKey: [k] }),
      ),
  });
}

function DeleteButton({ kind, id, label }: { kind: string; id: string; label: string }) {
  const queryClient = useQueryClient();
  const remove = useMutation({
    mutationFn: () => api(`/api/v1/${kind}/${id}`, { method: "DELETE" }),
    onSettled: () => queryClient.invalidateQueries(),
  });
  return (
    <Button
      variant="danger"
      disabled={remove.isPending}
      onClick={() => window.confirm(`Delete ${label}?`) && remove.mutate()}
    >
      Delete
    </Button>
  );
}

function nameOf(list: { id: string; name: string }[] | undefined, id: string | null) {
  return (id && list?.find((x) => x.id === id)?.name) || "—";
}

function DepartmentsTab({ canWrite }: { canWrite: boolean }) {
  const list = useList<Department>("departments");
  const create = useCreate("departments");
  const [name, setName] = useState("");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate({ name }, { onSuccess: () => setName("") });
  };
  return (
    <section className="flex flex-col gap-4">
      {canWrite && (
        <form onSubmit={submit} className="flex items-end gap-3">
          <TextInput
            label="New department"
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <Button type="submit" variant="primary" disabled={create.isPending}>
            Add
          </Button>
        </form>
      )}
      <ErrorNote error={list.error ?? create.error} />
      {list.isPending ? (
        <Loading />
      ) : list.data?.length === 0 ? (
        <Empty title="No departments yet." />
      ) : (
        <Table head={["Department", ""]}>
          {list.data?.map((d) => (
            <tr key={d.id}>
              <td className={cell}>{d.name}</td>
              <td className={`${cell} text-right`}>
                {canWrite && <DeleteButton kind="departments" id={d.id} label={d.name} />}
              </td>
            </tr>
          ))}
        </Table>
      )}
    </section>
  );
}

function TeamsTab({ canWrite }: { canWrite: boolean }) {
  const list = useList<Team>("teams");
  const departments = useList<Department>("departments");
  const create = useCreate("teams");
  const [name, setName] = useState("");
  const [departmentId, setDepartmentId] = useState("");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate({ name, department_id: departmentId || null }, { onSuccess: () => setName("") });
  };
  return (
    <section className="flex flex-col gap-4">
      {canWrite && (
        <form onSubmit={submit} className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
          <TextInput
            label="New team"
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <Select
            label="Department"
            value={departmentId}
            onChange={(e) => setDepartmentId(e.target.value)}
          >
            <option value="">None</option>
            {departments.data?.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </Select>
          <Button type="submit" variant="primary" disabled={create.isPending}>
            Add
          </Button>
        </form>
      )}
      <ErrorNote error={list.error ?? create.error} />
      {list.isPending ? (
        <Loading />
      ) : list.data?.length === 0 ? (
        <Empty title="No teams yet." />
      ) : (
        <Table head={["Team", "Department", ""]}>
          {list.data?.map((t) => (
            <tr key={t.id}>
              <td className={cell}>{t.name}</td>
              <td className={cell}>{nameOf(departments.data, t.department_id)}</td>
              <td className={`${cell} text-right`}>
                {canWrite && <DeleteButton kind="teams" id={t.id} label={t.name} />}
              </td>
            </tr>
          ))}
        </Table>
      )}
    </section>
  );
}

function ProjectsTab({ canWrite }: { canWrite: boolean }) {
  const list = useList<Project>("projects");
  const teams = useList<Team>("teams");
  const create = useCreate("projects");
  const [name, setName] = useState("");
  const [teamId, setTeamId] = useState("");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate({ name, team_id: teamId || null }, { onSuccess: () => setName("") });
  };
  return (
    <section className="flex flex-col gap-4">
      {canWrite && (
        <form onSubmit={submit} className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
          <TextInput
            label="New project"
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <Select label="Owning team" value={teamId} onChange={(e) => setTeamId(e.target.value)}>
            <option value="">None</option>
            {teams.data?.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name}
              </option>
            ))}
          </Select>
          <Button type="submit" variant="primary" disabled={create.isPending}>
            Add
          </Button>
        </form>
      )}
      <ErrorNote error={list.error ?? create.error} />
      {list.isPending ? (
        <Loading />
      ) : list.data?.length === 0 ? (
        <Empty title="No projects yet." />
      ) : (
        <Table head={["Project", "Team", "Status", ""]}>
          {list.data?.map((p) => (
            <tr key={p.id}>
              <td className={cell}>{p.name}</td>
              <td className={cell}>{nameOf(teams.data, p.team_id)}</td>
              <td className={cell}>{p.status}</td>
              <td className={`${cell} text-right`}>
                {canWrite && <DeleteButton kind="projects" id={p.id} label={p.name} />}
              </td>
            </tr>
          ))}
        </Table>
      )}
    </section>
  );
}

function PeopleTab({ canWrite }: { canWrite: boolean }) {
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const list = useList<Person>("people", q);
  const teams = useList<Team>("teams");
  const create = useCreate("people");
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [teamId, setTeamId] = useState("");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate(
      { email, full_name: fullName || null, team_id: teamId || null },
      {
        onSuccess: () => {
          setEmail("");
          setFullName("");
        },
      },
    );
  };
  return (
    <section className="flex flex-col gap-6">
      <div className="max-w-sm">
        <TextInput
          label="Search people"
          type="search"
          placeholder="Name or email"
          value={q}
          onChange={(e) =>
            setParams(
              (p) => {
                const next = new URLSearchParams(p);
                if (e.target.value) next.set("q", e.target.value);
                else next.delete("q");
                return next;
              },
              { replace: true },
            )
          }
        />
      </div>
      {canWrite && <PeopleImport />}
      {canWrite && (
        <form onSubmit={submit} className="grid gap-3 sm:grid-cols-[1fr_1fr_1fr_auto] sm:items-end">
          <TextInput
            label="Email"
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
          <TextInput
            label="Full name"
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
          />
          <Select label="Team" value={teamId} onChange={(e) => setTeamId(e.target.value)}>
            <option value="">None</option>
            {teams.data?.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name}
              </option>
            ))}
          </Select>
          <Button type="submit" variant="primary" disabled={create.isPending}>
            Add person
          </Button>
        </form>
      )}
      <ErrorNote error={list.error ?? create.error} />
      {list.isPending ? (
        <Loading />
      ) : list.data?.length === 0 ? (
        <Empty title="No people yet.">
          Add people one by one, or import your org chart as a CSV file.
        </Empty>
      ) : (
        <Table head={["Person", "Title", "Team", "Status", ""]}>
          {list.data?.map((p) => (
            <tr key={p.id}>
              <td className={cell}>
                <div>{p.full_name ?? p.email}</div>
                {p.full_name && <div className="text-xs text-muted">{p.email}</div>}
              </td>
              <td className={cell}>{p.title ?? "—"}</td>
              <td className={cell}>{nameOf(teams.data, p.team_id)}</td>
              <td className={cell}>{p.status}</td>
              <td className={`${cell} text-right`}>
                {canWrite && <DeleteButton kind="people" id={p.id} label={p.email} />}
              </td>
            </tr>
          ))}
        </Table>
      )}
    </section>
  );
}

function PeopleImport() {
  const queryClient = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const run = useMutation({
    mutationFn: (apply: boolean) => {
      const form = new FormData();
      if (file) form.append("file", file);
      return api<ImportResult>(`/api/v1/people/import?apply=${apply}`, { method: "POST", form });
    },
    onSuccess: (data) => {
      setResult(data);
      if (data.applied) void queryClient.invalidateQueries();
    },
  });
  const s = result?.summary;
  return (
    <div className="flex flex-col gap-3 border border-line p-4">
      <div>
        <h2 className="text-sm text-fg">Import org chart (CSV)</h2>
        <p className="text-xs text-muted">
          Columns: <span className="font-mono">email</span> (required), full_name, title,
          department, team, external_id, status. Preview first; nothing changes until you apply.
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <input
          aria-label="CSV file"
          type="file"
          accept=".csv,text/csv"
          className="text-sm text-muted file:mr-3 file:h-9 file:rounded-[2px] file:border file:border-line file:bg-transparent file:px-3 file:text-fg"
          onChange={(e) => {
            setFile(e.target.files?.[0] ?? null);
            setResult(null);
          }}
        />
        <Button disabled={!file || run.isPending} onClick={() => run.mutate(false)}>
          Preview
        </Button>
        {result && !result.applied && result.errors.length === 0 && (
          <Button variant="primary" disabled={run.isPending} onClick={() => run.mutate(true)}>
            Apply import
          </Button>
        )}
      </div>
      <ErrorNote error={run.error} />
      {s && (
        <div className="text-sm" aria-live="polite">
          <p>
            {result.applied ? "Imported" : "Preview"}: {s.rows} rows — {s.create} new, {s.update}{" "}
            updated, {s.unchanged} unchanged.
            {s.departments_to_create.length > 0 &&
              ` New departments: ${s.departments_to_create.join(", ")}.`}
            {s.teams_to_create.length > 0 && ` New teams: ${s.teams_to_create.join(", ")}.`}
          </p>
          {result.warnings.map((w) => (
            <p key={w} className="text-warning">
              {w}
            </p>
          ))}
          {result.errors.length > 0 && (
            <ul className="mt-2 list-disc pl-5 text-critical">
              {result.errors.slice(0, 20).map((err) => (
                <li key={`${err.row}-${err.field}`}>
                  Row {err.row} ({err.field}): {err.message}
                </li>
              ))}
              {result.errors.length > 20 && <li>…and {result.errors.length - 20} more.</li>}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
