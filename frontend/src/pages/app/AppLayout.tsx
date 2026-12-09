import { NavLink, Navigate, Outlet, useLocation } from "react-router";
import { ErrorNote, Loading } from "../../components/ui.tsx";
import { ROLE_LABELS } from "../../lib/api.ts";
import { can } from "../../lib/permissions.ts";
import { useSession } from "../../lib/sessionContext.ts";

/** Signed-in area: requires a session and an organization. */
export function AppLayout() {
  const session = useSession();
  const location = useLocation();

  if (session.isLoading)
    return (
      <div className="p-8">
        <Loading />
      </div>
    );
  if (session.isSignedOut) {
    return <Navigate to={`/login?return_to=${encodeURIComponent(location.pathname)}`} replace />;
  }
  if (session.error)
    return (
      <div className="p-8">
        <ErrorNote error={session.error} />
      </div>
    );
  if (!session.currentOrg) return <Navigate to="/onboarding" replace />;

  const role = session.currentOrg.role;
  const links = [
    { to: "/app/settings/members", label: "Members", show: can(role, "members:read") },
    { to: "/app/directory", label: "Directory", show: true },
    { to: "/app/audit", label: "Audit log", show: can(role, "audit:read") },
  ];

  return (
    <div className="flex min-h-screen">
      <aside className="flex w-60 shrink-0 flex-col gap-6 border-r border-graphite-700 bg-navy-900 px-4 py-5">
        <div className="text-sm font-semibold tracking-wide">◆ Cairn</div>
        <label className="flex flex-col gap-1 text-xs text-slate-400">
          Organization
          <select
            aria-label="Switch organization"
            className="h-9 rounded-[2px] border border-graphite-700 bg-graphite-950 px-2 text-sm text-ink-100"
            value={session.currentOrg.org_id}
            onChange={(e) => session.selectOrg(e.target.value)}
          >
            {session.me?.memberships.map((m) => (
              <option key={m.org_id} value={m.org_id}>
                {m.org_name}
              </option>
            ))}
          </select>
        </label>
        <nav aria-label="Main" className="flex flex-col gap-1 text-sm">
          {links
            .filter((l) => l.show)
            .map((l) => (
              <NavLink
                key={l.to}
                to={l.to}
                className={({ isActive }) =>
                  `rounded-[2px] px-2 py-1.5 ${isActive ? "bg-navy-800 text-ink-100" : "text-slate-400 hover:text-ink-100"}`
                }
              >
                {l.label}
              </NavLink>
            ))}
        </nav>
        <div className="mt-auto border-t border-graphite-700 pt-4 text-xs text-slate-400">
          <p className="truncate text-ink-100">{session.me?.email}</p>
          <p>{ROLE_LABELS[role]}</p>
          <button
            type="button"
            className="mt-2 underline-offset-4 hover:underline"
            onClick={() => void session.signOut()}
          >
            Sign out
          </button>
        </div>
      </aside>
      <main className="min-w-0 flex-1 px-8 py-8">
        {/* key: remount pages when the organization changes so no state carries across tenants */}
        <Outlet key={session.currentOrg.org_id} />
      </main>
    </div>
  );
}

export function AppHome() {
  const session = useSession();
  return (
    <Navigate
      to={
        can(session.currentOrg?.role, "members:read") ? "/app/settings/members" : "/app/directory"
      }
      replace
    />
  );
}
