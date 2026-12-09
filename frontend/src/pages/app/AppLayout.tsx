import { AlertsBell } from "../../components/AlertsBell.tsx";
import {
  ChevronsLeft,
  ChevronsRight,
  CircleDot,
  Command as CommandIcon,
  FlaskConical,
  LogOut,
  Moon,
  Search,
  Sun,
} from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { NavLink, Navigate, Outlet, useLocation, useNavigate, useSearchParams } from "react-router";
import { CommandPalette, type Command } from "../../components/CommandPalette.tsx";
import { DateRangePicker } from "../../components/DateRangePicker.tsx";
import { Logomark } from "../../components/Logo.tsx";
import { Popover } from "../../components/Popover.tsx";
import { Banner, ErrorNote, Loading } from "../../components/states.tsx";
import { Button } from "../../components/ui.tsx";
import { StatusChip } from "../../components/chips.tsx";
import { ROLE_LABELS, api, type Health, type Integration, type Person } from "../../lib/api.ts";
import { rangeSearch } from "../../lib/dateRange.ts";
import { NAV, navFor } from "../../lib/nav.ts";
import { can } from "../../lib/permissions.ts";
import { useSession } from "../../lib/sessionContext.ts";
import { getTheme, saveTheme, type Theme } from "../../lib/theme.ts";
import { timeAgo } from "../../lib/time.ts";
import { useOpenDemo } from "../../lib/useOpenDemo.ts";

const RAIL_KEY = "cairn.railCollapsed";
const TOP = new Set(["/app/overview", "/app/graph"]);

/** Signed-in area: requires a session and an organization. */
export function AppLayout() {
  const session = useSession();
  const location = useLocation();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [theme, setTheme] = useState<Theme>(getTheme);
  const [railPref, setCollapsed] = useState(() => localStorage.getItem(RAIL_KEY) === "1");
  // Phones always get the icon rail, so the page keeps its width.
  const narrow = useNarrow();
  const collapsed = railPref || narrow;
  const [paletteOpen, setPaletteOpen] = useState(false);
  const openDemo = useOpenDemo();

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const toggleTheme = useCallback(() => {
    setTheme((t) => {
      const next = t === "dark" ? "paper" : "dark";
      saveTheme(next);
      return next;
    });
  }, []);

  const role = session.currentOrg?.role;
  const nav = navFor(role);
  const keep = rangeSearch(params);
  const go = useCallback((to: string) => navigate(`${to}${keep}`), [navigate, keep]);

  const commands = useMemo<Command[]>(() => {
    const list: Command[] = navFor(role).map((n) => ({
      id: `page:${n.to}`,
      label: n.label,
      group: "Pages",
      hint: n.phase ? `Phase ${n.phase}` : undefined,
      keywords: n.question,
      run: () => go(n.to),
    }));
    if (can(role, "members:read"))
      list.push({
        id: "page:members",
        label: "Members",
        group: "Pages",
        keywords: "invite users roles",
        run: () => go("/app/settings/members"),
      });
    list.push({
      id: "page:directory",
      label: "Directory",
      group: "Pages",
      keywords: "people teams departments projects csv import",
      run: () => go("/app/settings/directory"),
    });
    if (can(role, "audit:read"))
      list.push({
        id: "page:audit",
        label: "Audit log",
        group: "Pages",
        keywords: "history changes",
        run: () => go("/app/settings/audit"),
      });
    if (can(role, "members:write"))
      list.push({
        id: "action:invite",
        label: "Invite a member",
        group: "Actions",
        keywords: "add user",
        run: () => go("/app/settings/members"),
      });
    if (can(role, "directory:write"))
      list.push({
        id: "action:import",
        label: "Import people from CSV",
        group: "Actions",
        keywords: "org chart upload",
        run: () => go("/app/settings/directory"),
      });
    for (const m of session.me?.memberships ?? []) {
      if (m.org_id === session.currentOrg?.org_id) continue;
      list.push({
        id: `org:${m.org_id}`,
        label: `Switch to ${m.org_name}`,
        group: "Organizations",
        keywords: "organization workspace",
        run: () => session.selectOrg(m.org_id),
      });
    }
    if (!session.me?.memberships.some((m) => m.is_demo))
      list.push({
        id: "action:demo",
        label: "Open the demo workspace",
        group: "Actions",
        keywords: "example sample data",
        run: () => openDemo.mutate(),
      });
    list.push({
      id: "action:theme",
      label: theme === "dark" ? "Switch to paper theme" : "Switch to dark theme",
      group: "Actions",
      keywords: "light mode appearance",
      run: toggleTheme,
    });
    list.push({
      id: "action:signout",
      label: "Sign out",
      group: "Actions",
      keywords: "log out",
      run: () => void session.signOut(),
    });
    return list;
  }, [role, session, go, theme, toggleTheme, openDemo]);

  const onPerson = useCallback(
    (p: Person) => navigate(`/app/settings/directory?tab=people&q=${encodeURIComponent(p.email)}`),
    [navigate],
  );

  if (session.isLoading)
    return (
      <div className="p-8">
        <Loading />
      </div>
    );
  if (session.isSignedOut) {
    return (
      <Navigate
        to={`/login?return_to=${encodeURIComponent(location.pathname + location.search)}`}
        replace
      />
    );
  }
  if (session.error)
    return (
      <div className="p-8">
        <ErrorNote error={session.error} onRetry={() => void session.refresh()} />
      </div>
    );
  if (!session.currentOrg) return <Navigate to="/onboarding" replace />;
  const org = session.currentOrg;

  const railItem = (n: (typeof NAV)[number]) => (
    <NavLink
      key={n.to}
      to={`${n.to}${keep}`}
      title={collapsed ? n.label : undefined}
      aria-label={collapsed ? n.label : undefined}
      className={({ isActive }) =>
        `flex h-8 items-center gap-2.5 rounded-[2px] px-2 text-[0.8125rem] transition-colors duration-[120ms] ${
          isActive ? "bg-hover text-fg" : "text-muted hover:text-fg"
        } ${collapsed ? "justify-center" : ""}`
      }
    >
      <n.icon aria-hidden="true" className="size-4 shrink-0" />
      {!collapsed && <span className="truncate">{n.label}</span>}
    </NavLink>
  );

  return (
    <div data-theme={theme} className="flex min-h-screen bg-page text-fg">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-50 focus:bg-raised focus:px-3 focus:py-2"
      >
        Skip to content
      </a>
      <aside
        className={`sticky top-0 flex h-screen shrink-0 flex-col gap-4 border-r border-line bg-surface px-3 py-4 transition-[width] duration-200 ${collapsed ? "w-16" : "w-[232px]"}`}
      >
        <div className={`flex items-center gap-2 px-1 ${collapsed ? "justify-center" : ""}`}>
          <Logomark />
          {!collapsed && <span className="text-sm font-semibold tracking-wide">Cairn</span>}
        </div>
        <nav aria-label="Main" className="flex flex-1 flex-col gap-0.5 overflow-y-auto">
          {nav.filter((n) => !n.section && TOP.has(n.to)).map(railItem)}
          {!collapsed ? (
            <p className="eyebrow mt-4 mb-1 px-2">Workspaces</p>
          ) : (
            <hr className="my-3 border-line" />
          )}
          {nav.filter((n) => n.section === "workspaces").map(railItem)}
          <div className="mt-4" />
          {nav.filter((n) => !n.section && !TOP.has(n.to)).map(railItem)}
        </nav>
        <button
          type="button"
          hidden={narrow}
          onClick={() => {
            setCollapsed((c) => {
              localStorage.setItem(RAIL_KEY, c ? "0" : "1");
              return !c;
            });
          }}
          aria-label={collapsed ? "Expand navigation" : "Collapse navigation"}
          className="flex h-8 items-center gap-2 rounded-[2px] px-2 text-xs text-muted hover:bg-hover hover:text-fg"
        >
          {collapsed ? (
            <ChevronsRight aria-hidden="true" className="mx-auto size-4" />
          ) : (
            <ChevronsLeft aria-hidden="true" className="size-4" />
          )}
          {!collapsed && "Collapse"}
        </button>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-1 border-b border-line bg-page/95 px-3 sm:gap-2 sm:px-4 backdrop-blur-none">
          <label className="sr-only" htmlFor="org-switcher">
            Organization
          </label>
          <select
            id="org-switcher"
            aria-label="Switch organization"
            className="h-8 max-w-24 truncate rounded-[2px] sm:max-w-48 border border-transparent bg-transparent px-2 text-[0.8125rem] font-medium text-fg hover:border-line"
            value={org.org_id}
            onChange={(e) => session.selectOrg(e.target.value)}
          >
            {session.me?.memberships.map((m) => (
              <option key={m.org_id} value={m.org_id}>
                {m.org_name}
              </option>
            ))}
          </select>
          <span className="hidden h-5 w-px bg-line sm:block" aria-hidden="true" />
          <DateRangePicker />
          <button
            type="button"
            onClick={() => setPaletteOpen(true)}
            className="ml-2 hidden h-8 min-w-56 items-center gap-2 rounded-[2px] border border-line px-2.5 text-[0.8125rem] text-muted hover:text-fg md:flex"
            aria-keyshortcuts="Control+K Meta+K"
          >
            <Search aria-hidden="true" className="size-4" />
            Search…
            <kbd className="ml-auto inline-flex items-center gap-0.5 font-mono text-[0.6875rem]">
              <CommandIcon aria-hidden="true" className="size-3" />K
            </kbd>
          </button>
          <div className="ml-auto flex items-center gap-1 sm:gap-2">
            <FreshnessPill isDemo={org.is_demo} onOpen={() => go("/app/integrations")} />
            <AlertsBell />
            <Popover
              label="Account menu"
              align="end"
              trigger={
                <span className="flex size-7 items-center justify-center rounded-full bg-raised text-xs font-semibold uppercase">
                  {(session.me?.name ?? session.me?.email ?? "?").slice(0, 2)}
                </span>
              }
            >
              {(close) => (
                <div className="flex w-60 flex-col p-1 text-[0.8125rem]">
                  <div className="px-2 py-2">
                    <p className="truncate text-fg">{session.me?.email}</p>
                    <p className="text-xs text-muted">
                      {ROLE_LABELS[org.role]} · {org.org_name}
                    </p>
                  </div>
                  <hr className="my-1 border-line" />
                  <button
                    type="button"
                    onClick={() => {
                      toggleTheme();
                      close();
                    }}
                    className="flex h-8 items-center gap-2 rounded-[2px] px-2 text-left hover:bg-hover"
                  >
                    {theme === "dark" ? (
                      <Sun aria-hidden="true" className="size-4 text-muted" />
                    ) : (
                      <Moon aria-hidden="true" className="size-4 text-muted" />
                    )}
                    {theme === "dark" ? "Paper theme" : "Dark theme"}
                  </button>
                  <button
                    type="button"
                    onClick={() => void session.signOut()}
                    className="flex h-8 items-center gap-2 rounded-[2px] px-2 text-left hover:bg-hover"
                  >
                    <LogOut aria-hidden="true" className="size-4 text-muted" /> Sign out
                  </button>
                </div>
              )}
            </Popover>
          </div>
        </header>

        {org.is_demo && (
          <Banner kind="demo">
            <strong className="font-semibold tracking-[0.04em]">DEMO DATA</strong>
            <span className="ml-2 text-muted">
              Every figure in this workspace is invented, to show how Cairn works. Nothing here
              describes a real company.
            </span>
          </Banner>
        )}

        <main
          id="main"
          tabIndex={-1}
          className="min-w-0 flex-1 px-4 py-6 outline-none sm:px-6 lg:px-8"
        >
          {/* key: remount pages when the organization changes so no state carries across tenants */}
          <Outlet key={org.org_id} />
        </main>
      </div>

      {paletteOpen && (
        <CommandPalette
          onClose={() => setPaletteOpen(false)}
          commands={commands}
          searchPeople
          onPerson={onPerson}
        />
      )}
    </div>
  );
}

const NARROW = "(max-width: 767px)";
function useNarrow(): boolean {
  return useSyncExternalStore(
    (onChange) => {
      if (typeof window.matchMedia !== "function") return () => {};
      const mq = window.matchMedia(NARROW);
      mq.addEventListener("change", onChange);
      return () => mq.removeEventListener("change", onChange);
    },
    () => typeof window.matchMedia === "function" && window.matchMedia(NARROW).matches,
    () => false,
  );
}

const WORST: Health[] = ["failing", "stale", "syncing", "healthy", "paused"];

/** Freshness of the connected providers at a glance: the worst state wins. */
function FreshnessPill({ isDemo, onOpen }: { isDemo: boolean; onOpen: () => void }) {
  const session = useSession();
  const canRead = can(session.currentOrg?.role, "integrations:read");
  const integrations = useQuery({
    queryKey: ["integrations"],
    queryFn: () => api<Integration[]>("/api/v1/integrations"),
    enabled: !isDemo && canRead,
    staleTime: 60_000,
  });
  if (!isDemo && (!canRead || !integrations.data)) return null;
  const list = integrations.data ?? [];
  const worst = WORST.find((h) => list.some((i) => i.health === h));
  const synced = list
    .map((i) => i.last_success_at)
    .filter((t): t is string => t !== null)
    .sort()[0];
  return (
    <Button
      size="sm"
      variant="ghost"
      onClick={onOpen}
      title="Data freshness. Opens Integrations."
      // On a phone the demo banner already says this; the header needs the room.
      className={isDemo ? "hidden sm:inline-flex" : ""}
    >
      {isDemo ? (
        <>
          <FlaskConical aria-hidden="true" className="size-3.5 text-warning" />
          <span className="sr-only sm:not-sr-only">Demo data</span>
        </>
      ) : !worst ? (
        <>
          <CircleDot aria-hidden="true" className="size-3.5 text-muted" />
          <span className="sr-only sm:not-sr-only">No integrations yet</span>
        </>
      ) : worst === "healthy" && synced ? (
        <StatusChip status="healthy" label={`Synced ${timeAgo(synced)}`} />
      ) : (
        <StatusChip status={worst} />
      )}
    </Button>
  );
}

export function AppHome() {
  const [params] = useSearchParams();
  return <Navigate to={`/app/overview${rangeSearch(params)}`} replace />;
}
