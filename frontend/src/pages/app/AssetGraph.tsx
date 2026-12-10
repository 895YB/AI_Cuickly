import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link } from "react-router";
import { ChartFrame, providerColor, Tooltip, type LegendItem } from "../../charts/index.ts";
import { useWidth } from "../../charts/useWidth.ts";
import { Empty, ErrorNote, Loading, PageHeader } from "../../components/ui.tsx";
import { api, type AssetGraph as GraphData } from "../../lib/api.ts";
import { centsToAmount, formatAmount, toCents } from "../../lib/money.ts";
import { COLUMNS, fold, providersOf, type Edge, type Node } from "../../lib/graph.ts";
import { EvidenceChip } from "../../components/chips.tsx";
import { NAV } from "../../lib/nav.ts";
import { useDateRange } from "../../lib/useDateRange.ts";

const QUESTION = NAV.find((n) => n.to === "/app/graph")?.question ?? "";
const HEIGHT = 480;
const NODE_W = 12;
const GAP = 10;
const LAST_LABEL = 160;
const NEUTRAL = "var(--c-muted)"; // "Other" groups and Unattributed
const PROJECT = "var(--c-fg)"; // Cairn projects receive spend from several providers
const STAGGER_MS = 110; // per column, for the entrance

type Hover =
  | { kind: "node"; node: Node; x: number; y: number }
  | { kind: "edge"; edge: Edge; x: number; y: number }
  | null;

export function AssetGraph() {
  const { range } = useDateRange();
  const query = useQuery({
    queryKey: ["asset-graph", range.start, range.end],
    queryFn: ({ signal }) =>
      api<GraphData>(`/api/v1/asset-graph?start=${range.start}&end=${range.end}`, { signal }),
    placeholderData: keepPreviousData,
  });
  const data = query.data;
  return (
    <div className="flex max-w-[1200px] flex-col gap-8">
      <PageHeader
        title="Asset Graph"
        question={QUESTION}
        chips={data?.evidence === "demo" ? <EvidenceChip evidence="demo" /> : undefined}
      />
      <ErrorNote error={query.error} onRetry={() => void query.refetch()} />
      {query.isPending ? (
        <Loading />
      ) : data && data.evidence === "none" ? (
        <Empty
          title="No spend to map yet"
          action={
            <Link
              to="/app/integrations"
              className="inline-flex h-9 items-center px-3 text-sm text-accent-text underline-offset-4 hover:underline"
            >
              Go to Integrations
            </Link>
          }
        >
          The graph traces each dollar from a provider through its projects or workspaces, API keys
          and models to your Cairn projects. It appears once a provider has synced spend for the
          selected range.
        </Empty>
      ) : data ? (
        <Graph data={data} rangeLabel={range.label} refreshing={query.isPlaceholderData} />
      ) : null}
    </div>
  );
}

/** Every edge upstream and downstream of a node: the paths its spend takes. */
function lineage(id: string, edges: Edge[]): Set<Edge> {
  const out = new Set<Edge>();
  const walk = (start: string, forward: boolean) => {
    const stack = [start];
    const seen = new Set<string>();
    while (stack.length) {
      const cur = stack.pop() as string;
      if (seen.has(cur)) continue;
      seen.add(cur);
      for (const e of edges) {
        if ((forward ? e.source : e.target) !== cur) continue;
        out.add(e);
        stack.push(forward ? e.target : e.source);
      }
    }
  };
  walk(id, true);
  walk(id, false);
  return out;
}

function Graph({
  data,
  rangeLabel,
  refreshing,
}: {
  data: GraphData;
  rangeLabel: string;
  refreshing: boolean;
}) {
  const [ref, measured] = useWidth<HTMLDivElement>(960);
  const width = Math.max(720, measured);
  const [hover, setHover] = useState<Hover>(null);
  const { nodes, edges } = useMemo(() => fold(data), [data]);
  const total = toCents(data.total);
  const labels = new Map(nodes.map((n) => [n.id, n.label]));
  const provider = useMemo(() => providersOf(nodes, edges), [nodes, edges]);
  const last = COLUMNS.length - 1;

  const nodeColor = (n: Node) => {
    if (n.id === "p:unattributed") return NEUTRAL;
    if (n.column === last) return PROJECT;
    const p = provider.get(n.id);
    return p ? providerColor(p) : NEUTRAL;
  };
  const edgeColor = (e: Edge) => {
    const p = provider.get(e.source) ?? provider.get(e.target);
    return p ? providerColor(p) : NEUTRAL;
  };

  const layout = useMemo(() => {
    const maxCount = Math.max(...COLUMNS.map((_, c) => nodes.filter((n) => n.column === c).length));
    const scale = (HEIGHT - GAP * (maxCount - 1)) / Math.max(Number(total), 1e-9);
    const step = (width - LAST_LABEL - NODE_W) / (COLUMNS.length - 1);
    const pos = new Map<string, { x: number; y: number; h: number; out: number; in: number }>();
    for (let c = 0; c < COLUMNS.length; c++) {
      let y = 0;
      for (const n of nodes.filter((m) => m.column === c)) {
        const h = Math.max(1, Number(n.cents) * scale);
        pos.set(n.id, { x: c * step, y, h, out: 0, in: 0 });
        y += h + GAP;
      }
    }
    const order = (id: string) => pos.get(id)?.y ?? 0;
    const column = new Map(nodes.map((n) => [n.id, n.column]));
    const bands = [...edges]
      .sort((a, b) => order(a.source) - order(b.source) || order(a.target) - order(b.target))
      .map((e) => {
        const s = pos.get(e.source);
        const t = pos.get(e.target);
        if (!s || !t) return null;
        const h = Math.max(0.75, Number(e.cents) * scale);
        const y0 = s.y + s.out;
        const y1 = t.y + t.in;
        s.out += h;
        t.in += h;
        const x0 = s.x + NODE_W;
        const x1 = t.x;
        const mid = (x0 + x1) / 2;
        const d = `M${x0},${y0} C${mid},${y0} ${mid},${y1} ${x1},${y1} L${x1},${y1 + h} C${mid},${y1 + h} ${mid},${y0 + h} ${x0},${y0 + h} Z`;
        return { e, d, cx: mid, cy: (y0 + y1) / 2 + h / 2, column: column.get(e.source) ?? 0 };
      })
      .filter((b) => b !== null);
    return { pos, bands, step };
  }, [nodes, edges, total, width]);

  const lit = useMemo(
    () =>
      hover?.kind === "node"
        ? lineage(hover.node.id, edges)
        : hover?.kind === "edge"
          ? new Set([hover.edge])
          : null,
    [hover, edges],
  );
  const litNodes = useMemo(() => {
    if (!lit) return null;
    const ids = new Set<string>();
    for (const e of lit) ids.add(e.source).add(e.target);
    if (hover?.kind === "node") ids.add(hover.node.id);
    return ids;
  }, [lit, hover]);

  const share = (cents: bigint) =>
    total ? `${(Number((cents * 1000n) / total) / 10).toFixed(1)}%` : "";

  const legend: LegendItem[] = [
    ...nodes
      .filter((n) => n.column === 0)
      .map((n) => ({ label: n.label, color: providerColor(n.label) })),
    { label: "Cairn project", color: PROJECT },
    ...(nodes.some((n) => n.id === "p:unattributed")
      ? [{ label: "Unattributed", color: NEUTRAL }]
      : []),
  ];

  const table = {
    columns: ["From", "To", "Spend"],
    numeric: [false, false, true],
    rows: [...edges]
      .sort((a, b) => (b.cents > a.cents ? 1 : -1))
      .map((e) => [
        labels.get(e.source) ?? e.source,
        labels.get(e.target) ?? e.target,
        formatAmount(centsToAmount(e.cents)),
      ]),
  };

  const showNode = (n: Node) => {
    const p = layout.pos.get(n.id);
    if (p) setHover({ kind: "node", node: n, x: p.x, y: p.y + p.h / 2 });
  };
  const hovered = hover?.kind === "node" ? hover.node : null;

  return (
    <ChartFrame
      title={`Where ${formatAmount(data.total)} went, ${rangeLabel.toLowerCase()}`}
      summary={`Spend of ${formatAmount(data.total)} traced from ${nodes.filter((n) => n.column === 0).length} provider accounts through API keys and models to ${nodes.filter((n) => n.column === last).length} Cairn project groups. Each column adds up to the same total.`}
      legend={legend}
      table={table}
      refreshing={refreshing}
    >
      <div ref={ref} className="relative overflow-x-auto" onMouseLeave={() => setHover(null)}>
        <div
          className="relative mb-3 h-4 text-[0.6875rem] tracking-[0.08em] text-muted uppercase"
          style={{ width }}
        >
          {COLUMNS.map((c, i) => (
            <span
              key={c}
              className="absolute truncate"
              style={{
                left: i * layout.step,
                width: i === last ? LAST_LABEL : layout.step - 8,
              }}
            >
              <span className="num mr-1.5 text-fg/40">{String(i + 1).padStart(2, "0")}</span>
              {c}
            </span>
          ))}
        </div>
        <svg
          width={width}
          height={HEIGHT + 4}
          role="group"
          aria-label="Asset graph. Tab through the nodes to trace each one's spend."
          className="block"
        >
          <g>
            {layout.bands.map((b) => (
              <path
                key={`${b.e.source}→${b.e.target}`}
                d={b.d}
                fill={edgeColor(b.e)}
                fillOpacity={lit ? (lit.has(b.e) ? 0.6 : 0.05) : 0.28}
                onMouseEnter={() => setHover({ kind: "edge", edge: b.e, x: b.cx, y: b.cy })}
                className="chart-fade transition-[fill-opacity] duration-200"
                style={{ animationDelay: `${b.column * STAGGER_MS + 80}ms` }}
              />
            ))}
          </g>
          {nodes.map((n) => {
            const p = layout.pos.get(n.id);
            if (!p) return null;
            const isLast = n.column === last;
            const labelWidth = isLast ? LAST_LABEL - 12 : layout.step - NODE_W - 16;
            const dim = litNodes !== null && !litNodes.has(n.id);
            return (
              <g
                key={n.id}
                tabIndex={0}
                role="img"
                aria-label={`${COLUMNS[n.column]}: ${n.label}, ${formatAmount(centsToAmount(n.cents))}, ${share(n.cents)} of spend`}
                onMouseEnter={() => showNode(n)}
                onFocus={() => showNode(n)}
                onBlur={() => setHover(null)}
                opacity={dim ? 0.35 : 1}
                className="chart-fade cursor-default outline-none transition-opacity duration-200 [&:focus-visible>rect:nth-child(2)]:stroke-[var(--c-accent)] [&:focus-visible>rect:nth-child(2)]:stroke-2"
                style={{ animationDelay: `${n.column * STAGGER_MS}ms` }}
              >
                {/* Hit target taller than the mark. */}
                <rect
                  x={p.x - 4}
                  y={p.y - 3}
                  width={NODE_W + 8}
                  height={p.h + 6}
                  fill="transparent"
                />
                <rect x={p.x} y={p.y} width={NODE_W} height={p.h} rx={3} fill={nodeColor(n)} />
                {p.h >= 14 && (
                  <foreignObject
                    x={p.x + NODE_W + 8}
                    y={p.y + p.h / 2 - 16}
                    width={labelWidth}
                    height={32}
                    className="pointer-events-none"
                  >
                    <div className="flex h-full flex-col justify-center text-[0.75rem] leading-tight">
                      <span
                        className={`truncate [text-shadow:0_0_4px_var(--c-surface)] ${hovered?.id === n.id ? "font-semibold text-fg" : "font-medium text-fg"}`}
                      >
                        {n.label}
                      </span>
                      <span className="num truncate text-muted [text-shadow:0_0_4px_var(--c-surface)]">
                        {formatAmount(centsToAmount(n.cents), { compact: true })}
                        <span className="ml-1.5 text-fg/55">{share(n.cents)}</span>
                      </span>
                    </div>
                  </foreignObject>
                )}
              </g>
            );
          })}
        </svg>
        {hover && (
          <Tooltip
            x={hover.x + (hover.kind === "node" ? NODE_W : 0)}
            y={hover.y + 20}
            width={width}
            title={
              hover.kind === "node"
                ? `${COLUMNS[hover.node.column]}: ${hover.node.label}`
                : `${labels.get(hover.edge.source)} → ${labels.get(hover.edge.target)}`
            }
            rows={[
              {
                label: hover.kind === "node" ? (hover.node.detail ?? "Spend") : "Spend",
                value: formatAmount(
                  centsToAmount(hover.kind === "node" ? hover.node.cents : hover.edge.cents),
                ),
                color: hover.kind === "node" ? nodeColor(hover.node) : edgeColor(hover.edge),
              },
            ]}
            footer={{
              label: "Share of spend",
              value: share(hover.kind === "node" ? hover.node.cents : hover.edge.cents),
            }}
          />
        )}
      </div>
      <p className="text-xs text-muted">
        {data.evidence === "demo"
          ? "Demo data: real model names with invented usage and spend, and invented workspaces and API keys, consistent with the demo Overview and Cost pages."
          : "Measured from provider cost reports. Map projects, workspaces and keys to Cairn projects on the Integrations page to shrink “Unattributed”."}{" "}
        Hover or focus a node to trace where its spend comes from and goes.
      </p>
    </ChartFrame>
  );
}
