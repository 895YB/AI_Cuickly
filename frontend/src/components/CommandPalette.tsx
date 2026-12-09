import { useQuery } from "@tanstack/react-query";
import { CornerDownLeft, Search, User } from "lucide-react";
import { useEffect, useId, useMemo, useState, type KeyboardEvent } from "react";
import { api, type Person } from "../lib/api.ts";

export type Command = {
  id: string;
  label: string;
  group: string;
  hint?: string;
  keywords?: string;
  run: () => void;
};

const RECENT_KEY = "cairn.recentCommands";

function loadRecent(): string[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(RECENT_KEY) ?? "[]");
    return Array.isArray(value)
      ? value.filter((v): v is string => typeof v === "string").slice(0, 5)
      : [];
  } catch {
    return [];
  }
}

function saveRecent(id: string) {
  try {
    localStorage.setItem(
      RECENT_KEY,
      JSON.stringify([id, ...loadRecent().filter((r) => r !== id)].slice(0, 5)),
    );
  } catch {
    /* ignore */
  }
}

function matches(command: Command, query: string): boolean {
  const haystack = `${command.label} ${command.group} ${command.keywords ?? ""}`.toLowerCase();
  return query
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .every((word) => haystack.includes(word));
}

/** ⌘K / Ctrl-K palette. A combobox over pages, actions and people, fully keyboard-driven.
 *  Callers pass only the commands the user's role allows, and render it only while open. */
export function CommandPalette({
  onClose,
  commands,
  searchPeople,
  onPerson,
}: {
  onClose: () => void;
  commands: Command[];
  searchPeople: boolean;
  onPerson: (person: Person) => void;
}) {
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const listId = useId();

  // Mounted only while open: remember what had focus, and give it back on close.
  useEffect(() => {
    const previous = document.activeElement;
    return () => {
      if (previous instanceof HTMLElement) previous.focus();
    };
  }, []);

  const trimmed = query.trim();
  const people = useQuery({
    queryKey: ["palette-people", trimmed],
    queryFn: ({ signal }) =>
      api<Person[]>(`/api/v1/people?limit=5&q=${encodeURIComponent(trimmed)}`, { signal }),
    enabled: searchPeople && trimmed.length >= 2,
    staleTime: 10_000,
  });

  const results = useMemo(() => {
    if (!trimmed) {
      const recent = loadRecent()
        .map((id) => commands.find((c) => c.id === id))
        .filter((c): c is Command => !!c)
        .map((c) => ({ ...c, group: "Recent" }));
      return [...recent, ...commands.filter((c) => !recent.some((r) => r.id === c.id))];
    }
    // Commands whose own label matches come before keyword-only matches.
    const q = trimmed.toLowerCase();
    const found = commands
      .filter((c) => matches(c, trimmed))
      .map((c, i) => ({ c, i, rank: c.label.toLowerCase().includes(q) ? 0 : 1 }))
      .sort((a, b) => a.rank - b.rank || a.i - b.i)
      .map(({ c }) => c);
    const personCommands: Command[] = (people.data ?? []).map((p) => ({
      id: `person:${p.id}`,
      label: p.full_name ?? p.email,
      hint: p.full_name ? p.email : undefined,
      group: "People",
      run: () => onPerson(p),
    }));
    return [...found, ...personCommands];
  }, [trimmed, commands, people.data, onPerson]);

  const execute = (command: Command | undefined) => {
    if (!command) return;
    if (!command.id.startsWith("person:")) saveRecent(command.id);
    onClose();
    command.run();
  };

  const onKey = (e: KeyboardEvent) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((a) => (results.length ? (a + 1) % results.length : 0));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((a) => (results.length ? (a - 1 + results.length) % results.length : 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      execute(results[active]);
    } else if (e.key === "Escape") {
      e.preventDefault();
      onClose();
    } else if (e.key === "Tab") {
      e.preventDefault(); // keep focus inside the dialog
    }
  };

  let lastGroup = "";
  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/50 px-4 pt-[12vh]"
      onPointerDown={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Command palette"
        className="w-full max-w-xl overflow-hidden rounded-[6px] border border-line bg-raised shadow-[0_8px_24px_rgb(0_0_0/0.35)]"
        onPointerDown={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2 border-b border-line px-3">
          <Search aria-hidden="true" className="size-4 text-muted" />
          <input
            autoFocus
            role="combobox"
            aria-expanded="true"
            aria-controls={listId}
            aria-autocomplete="list"
            aria-activedescendant={results[active] ? `${listId}-${active}` : undefined}
            aria-label="Search pages, actions and people"
            placeholder="Search pages, actions and people…"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setActive(0);
            }}
            onKeyDown={onKey}
            className="h-12 flex-1 bg-transparent text-sm text-fg outline-none placeholder:text-muted"
          />
          <kbd className="rounded-[2px] border border-line px-1.5 font-mono text-[0.6875rem] text-muted">
            Esc
          </kbd>
        </div>
        <ul
          id={listId}
          role="listbox"
          aria-label="Results"
          className="max-h-80 overflow-y-auto p-1"
        >
          {results.length === 0 && (
            <li className="px-3 py-6 text-center text-sm text-muted" role="presentation">
              {people.isFetching ? "Searching…" : "No matches."}
            </li>
          )}
          {results.map((r, i) => {
            const header = r.group !== lastGroup ? r.group : null;
            lastGroup = r.group;
            return (
              <li key={`${r.group}-${r.id}`} role="presentation">
                {header && (
                  <div role="presentation" className="eyebrow px-2 pt-2 pb-1">
                    {header}
                  </div>
                )}
                <div
                  id={`${listId}-${i}`}
                  role="option"
                  aria-selected={i === active}
                  onPointerMove={() => setActive(i)}
                  onClick={() => execute(r)}
                  className={`flex h-9 cursor-pointer items-center gap-2 rounded-[2px] px-2 text-sm ${i === active ? "bg-hover text-fg" : "text-fg"}`}
                >
                  {r.group === "People" && (
                    <User aria-hidden="true" className="size-4 text-muted" />
                  )}
                  <span className="truncate">{r.label}</span>
                  {r.hint && <span className="truncate text-xs text-muted">{r.hint}</span>}
                  {i === active && (
                    <CornerDownLeft aria-hidden="true" className="ml-auto size-3.5 text-muted" />
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}
