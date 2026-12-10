import type { AssetGraph } from "./api.ts";
import { toCents } from "./money.ts";

export const COLUMNS = [
  "Provider",
  "Project or workspace",
  "API key",
  "Model or charge",
  "Cairn project",
];
const KEEP = 7; // per column; the rest fold into "Other"

export type Node = {
  id: string;
  column: number;
  label: string;
  detail: string | null;
  cents: bigint;
};
export type Edge = { source: string; target: string; cents: bigint };

/** Keeps the largest nodes in each column and folds the rest into one "Other" node, so the
 *  graph stays legible. Column totals are unchanged. */
export function fold(data: AssetGraph): { nodes: Node[]; edges: Edge[] } {
  const alias = new Map<string, string>();
  const nodes: Node[] = [];
  for (let col = 0; col < COLUMNS.length; col++) {
    const inCol = data.nodes
      .filter((n) => n.column === col)
      .map((n) => ({ ...n, cents: toCents(n.spend) }))
      .sort((a, b) => (b.cents > a.cents ? 1 : b.cents < a.cents ? -1 : 0));
    const kept = inCol.length > KEEP + 1 ? inCol.slice(0, KEEP) : inCol;
    const rest = inCol.slice(kept.length);
    for (const n of kept) {
      alias.set(n.id, n.id);
      nodes.push({ id: n.id, column: col, label: n.label, detail: n.detail, cents: n.cents });
    }
    if (rest.length) {
      const id = `other:${col}`;
      for (const n of rest) alias.set(n.id, id);
      nodes.push({
        id,
        column: col,
        label: `Other (${rest.length})`,
        detail: null,
        cents: rest.reduce((s, n) => s + n.cents, 0n),
      });
    }
  }
  const merged = new Map<string, Edge>();
  for (const e of data.edges) {
    const source = alias.get(e.source) ?? e.source;
    const target = alias.get(e.target) ?? e.target;
    const key = `${source}→${target}`;
    const prev = merged.get(key);
    merged.set(key, { source, target, cents: (prev?.cents ?? 0n) + toCents(e.spend) });
  }
  return { nodes, edges: [...merged.values()] };
}

/** Which provider each node's spend comes from (null when it mixes providers), following the
 *  edges from the provider column. "Other" groups that mix providers pass nothing on, so a
 *  model reached partly through "Other (6)" still takes its provider from its other sources. */
export function providersOf(nodes: Node[], edges: Edge[]): Map<string, string | null> {
  const provider = new Map<string, string | null>();
  for (const n of nodes) if (n.column === 0) provider.set(n.id, n.label);
  for (let c = 1; c < COLUMNS.length; c++) {
    for (const n of nodes.filter((m) => m.column === c)) {
      const from = new Set<string>();
      for (const e of edges) {
        const p = e.target === n.id ? provider.get(e.source) : undefined;
        if (p) from.add(p);
      }
      provider.set(n.id, from.size === 1 ? ([...from][0] ?? null) : null);
    }
  }
  return provider;
}
