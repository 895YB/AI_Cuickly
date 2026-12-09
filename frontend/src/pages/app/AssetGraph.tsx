import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link } from "react-router";
import { ChartFrame, Tooltip } from "../../charts/index.ts";
import { useWidth } from "../../charts/useWidth.ts";
import { Empty, ErrorNote, Loading, PageHeader } from "../../components/ui.tsx";
import { api, type AssetGraph as GraphData } from "../../lib/api.ts";
import { centsToAmount, formatAmount, toCents } from "../../lib/money.ts";
import { COLUMNS, fold, type Edge, type Node } from "../../lib/graph.ts";
import { EvidenceChip } from "../../components/chips.tsx";
import { NAV } from "../../lib/nav.ts";
import { useDateRange } from "../../lib/useDateRange.ts";

const QUESTION = NAV.find((n) => n.to === "/app/graph")?.question ?? "";
const HEIGHT = 460;
const NODE_W = 10;
const GAP = 8;
const LAST_LABEL = 150;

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
        return { e, d, cx: mid, cy: (y0 + y1) / 2 + h / 2 };
      })
      .filter((b) => b !== null);
    return { pos, bands, step };
  }, [nodes, edges, total, width]);

  const share = (cents: bigint) =>
    total ? `${(Number((cents * 1000n) / total) / 10).toFixed(1)}% of total` : "";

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
  const highlighted = (e: Edge) =>
    hover?.kind === "node"
      ? e.source === hover.node.id || e.target === hover.node.id
      : hover?.kind === "edge"
        ? hover.edge === e
        : false;

  return (
    <ChartFrame
      title={`Where ${formatAmount(data.total)} went, ${rangeLabel.toLowerCase()}`}
      summary={`Spend of ${formatAmount(data.total)} traced from ${nodes.filter((n) => n.column === 0).length} provider accounts through API keys and models to ${nodes.filter((n) => n.column === 4).length} Cairn project groups. Each column adds up to the same total.`}
      table={table}
      refreshing={refreshing}
    >
      <div ref={ref} className="relative overflow-x-auto" onMouseLeave={() => setHover(null)}>
        <div className="mb-2 flex text-xs tracking-[0.08em] text-muted uppercase" style={{ width }}>
          {COLUMNS.map((c, i) => (
            <span
              key={c}
              className="absolute truncate"
              style={{
                left: i * layout.step,
                width: i === COLUMNS.length - 1 ? LAST_LABEL : layout.step - 8,
              }}
            >
              {c}
            </span>
          ))}
          <span className="invisible">.</span>
        </div>
        <svg
          width={width}
          height={HEIGHT + 4}
          role="img"
          aria-label="Asset graph"
          className="block"
        >
          <g>
            {layout.bands.map((b) => (
              <path
                key={`${b.e.source}→${b.e.target}`}
                d={b.d}
                fill="var(--c-series-1)"
                fillOpacity={hover ? (highlighted(b.e) ? 0.5 : 0.08) : 0.22}
                onMouseEnter={() => setHover({ kind: "edge", edge: b.e, x: b.cx, y: b.cy })}
                className="transition-[fill-opacity] duration-150"
              />
            ))}
          </g>
          {nodes.map((n) => {
            const p = layout.pos.get(n.id);
            if (!p) return null;
            const last = n.column === COLUMNS.length - 1;
            const unattributed = n.id === "p:unattributed";
            const labelWidth = last ? LAST_LABEL - 12 : layout.step - NODE_W - 16;
            return (
              <g
                key={n.id}
                onMouseEnter={() => setHover({ kind: "node", node: n, x: p.x, y: p.y + p.h / 2 })}
              >
                {/* Hit target taller than the mark. */}
                <rect
                  x={p.x - 4}
                  y={p.y - 3}
                  width={NODE_W + 8}
                  height={p.h + 6}
                  fill="transparent"
                />
                <rect
                  x={p.x}
                  y={p.y}
                  width={NODE_W}
                  height={p.h}
                  rx={2}
                  fill={unattributed ? "var(--c-muted)" : "var(--c-series-1)"}
                />
                {p.h >= 14 && (
                  <foreignObject
                    x={p.x + NODE_W + 6}
                    y={p.y + p.h / 2 - 16}
                    width={labelWidth}
                    height={32}
                    className="pointer-events-none"
                  >
                    <div className="flex h-full flex-col justify-center text-[0.75rem] leading-tight">
                      <span className="truncate text-fg [text-shadow:0_0_3px_var(--c-page)]">
                        {n.label}
                      </span>
                      <span className="num truncate text-muted [text-shadow:0_0_3px_var(--c-page)]">
                        {formatAmount(centsToAmount(n.cents), { compact: true })}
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
            x={hover.x}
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
              },
            ]}
            footer={{
              label: "Share",
              value: share(hover.kind === "node" ? hover.node.cents : hover.edge.cents).replace(
                " of total",
                "",
              ),
            }}
          />
        )}
      </div>
      <p className="mt-3 text-xs text-muted">
        {data.evidence === "demo"
          ? "Demo data: invented workspaces, API keys and models with generic names, consistent with the demo Overview and Cost pages."
          : "Measured from provider cost reports. Map projects, workspaces and keys to Cairn projects on the Integrations page to shrink “Unattributed”."}
      </p>
    </ChartFrame>
  );
}
