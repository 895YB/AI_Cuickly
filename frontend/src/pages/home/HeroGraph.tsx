import { useEffect, useRef } from "react";
import { formatAmount, sumCents, formatCents } from "../../lib/money.ts";
import { LEDGER_LINES } from "./demoData.ts";

/** "The Living Ledger" hero art: ~60 nodes (people → teams → apps → models → providers) with
 *  particles flowing right into a USD ledger. Pure SVG + SMIL, no libraries. The static render
 *  is the poster; motion stops off-screen and under prefers-reduced-motion. */

type Kind = "person" | "team" | "app" | "model" | "provider";
type Node = { id: string; kind: Kind; x: number; y: number; label?: string };

function rng(seed: number) {
  return () => {
    seed |= 0;
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const W = 560;
const H = 460;
const PROVIDERS = ["OpenAI", "Anthropic", "Google"];
const MODELS = ["Large", "Mini", "Large v2", "Fast", "Pro", "Embed"];
const MODEL_PROVIDER = [0, 0, 1, 1, 2, 2];
const APPS = [
  "Support Assistant",
  "Search Rerank",
  "Code Review Bot",
  "Docs Summarizer",
  "Internal Chat",
];
const APP_MODELS = [[0, 2], [1, 4], [2, 3], [3], [0, 5]];
const TEAMS = 6;
const TEAM_APPS = [[0], [2], [1], [2, 3], [1, 4], [0, 4]];

function at<T>(list: T[], i: number): T {
  const v = list[i];
  if (v === undefined) throw new Error(`index ${i} out of range`);
  return v;
}

function build() {
  const r = rng(7);
  const nodes: Node[] = [];
  const edges: { from: Node; to: Node }[] = [];
  const spread = (n: number, i: number, pad = 40) => pad + ((H - pad * 2) * (i + 0.5)) / n;
  const providers = PROVIDERS.map((p, i) => ({
    id: `p${i}`,
    kind: "provider" as const,
    x: 520,
    y: spread(3, i, 90),
    label: p,
  }));
  const models = MODELS.map((m, i) => ({
    id: `m${i}`,
    kind: "model" as const,
    x: 425 + r() * 10,
    y: spread(6, i, 50),
    label: m,
  }));
  const apps = APPS.map((a, i) => ({
    id: `a${i}`,
    kind: "app" as const,
    x: 310 + r() * 14,
    y: spread(5, i, 60),
    label: a,
  }));
  const teams = Array.from({ length: TEAMS }, (_, i) => ({
    id: `t${i}`,
    kind: "team" as const,
    x: 190 + r() * 16,
    y: spread(TEAMS, i, 50),
  }));
  const people = Array.from({ length: 40 }, (_, i) => ({
    id: `u${i}`,
    kind: "person" as const,
    x: 24 + r() * 96,
    y: spread(40, i, 24) + (r() - 0.5) * 10,
  }));
  nodes.push(...people, ...teams, ...apps, ...models, ...providers);
  people.forEach((p, i) =>
    edges.push({ from: p, to: at(teams, Math.min(TEAMS - 1, Math.floor((i / 40) * TEAMS))) }),
  );
  teams.forEach((t, i) =>
    at(TEAM_APPS, i).forEach((a) => edges.push({ from: t, to: at(apps, a) })),
  );
  apps.forEach((a, i) =>
    at(APP_MODELS, i).forEach((m) => edges.push({ from: a, to: at(models, m) })),
  );
  models.forEach((m, i) => edges.push({ from: m, to: at(providers, at(MODEL_PROVIDER, i)) }));
  providers.forEach((p) =>
    edges.push({ from: p, to: { id: "ledger", kind: "provider", x: W, y: p.y } }),
  );
  return { nodes, edges };
}

const GRAPH = build();

function curve(a: { x: number; y: number }, b: { x: number; y: number }) {
  const mx = (a.x + b.x) / 2;
  return `M${a.x.toFixed(1)},${a.y.toFixed(1)}C${mx.toFixed(1)},${a.y.toFixed(1)} ${mx.toFixed(1)},${b.y.toFixed(1)} ${b.x.toFixed(1)},${b.y.toFixed(1)}`;
}

/** Particle routes: chains person → team → app → model → provider → ledger. */
function routes() {
  const byFrom = new Map<string, { from: Node; to: Node }[]>();
  for (const e of GRAPH.edges) byFrom.set(e.from.id, [...(byFrom.get(e.from.id) ?? []), e]);
  const r = rng(11);
  const paths: string[] = [];
  for (let k = 0; k < 14; k++) {
    let node = at(GRAPH.nodes, Math.floor(r() * 40));
    let d = `M${node.x.toFixed(1)},${node.y.toFixed(1)}`;
    for (let step = 0; step < 6; step++) {
      const options = byFrom.get(node.id);
      if (!options?.length) break;
      const edge = at(options, Math.floor(r() * options.length));
      d += curve(edge.from, edge.to).replace(/^M[^C]+/, "");
      node = edge.to;
    }
    paths.push(d);
  }
  return paths;
}

const ROUTES = routes();
const RADIUS: Record<Kind, number> = { person: 2.2, team: 4, app: 5, model: 4.5, provider: 7 };
const TYPE_LABEL: Record<Kind, string> = {
  person: "Person",
  team: "Team",
  app: "App",
  model: "Model",
  provider: "Provider",
};

export function HeroGraph() {
  const svg = useRef<SVGSVGElement>(null);

  useEffect(() => {
    const el = svg.current;
    if (!el || typeof IntersectionObserver === "undefined") return;
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    const observer = new IntersectionObserver(([entry]) => {
      if (entry?.isIntersecting && !reduce?.matches) el.unpauseAnimations?.();
      else el.pauseAnimations?.();
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const total = sumCents(LEDGER_LINES.map((l) => l.amount));
  return (
    <div className="relative grid grid-cols-1 items-center gap-6 lg:grid-cols-[1fr_16rem]">
      <svg
        ref={svg}
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label="Illustration: people, teams, apps and models connect to AI providers, and their spend flows into one USD ledger."
        className="hero-graph h-auto w-full"
      >
        <g fill="none" stroke="#8A93A3" strokeOpacity="0.22" strokeWidth="0.8">
          {GRAPH.edges.map((e, i) => (
            <path key={i} d={curve(e.from, e.to)} />
          ))}
        </g>
        {GRAPH.nodes.map((n) => (
          <g key={n.id} className="hero-node">
            <title>{n.label ? `${TYPE_LABEL[n.kind]}: ${n.label}` : TYPE_LABEL[n.kind]}</title>
            <circle
              cx={n.x}
              cy={n.y}
              r={RADIUS[n.kind]}
              fill={n.kind === "provider" ? "#C8F25A" : n.kind === "person" ? "#8A93A3" : "#E9ECEF"}
              fillOpacity={n.kind === "person" ? 0.55 : 0.92}
              stroke="#0F1522"
              strokeWidth="2"
            />
            {n.label && n.kind !== "model" && (
              <text
                x={n.kind === "provider" ? n.x - 12 : n.x}
                y={n.kind === "provider" ? n.y + 4 : n.y - 10}
                textAnchor={n.kind === "provider" ? "end" : "middle"}
                fill="#AEB5C2"
                fontSize="15"
              >
                {n.label}
              </text>
            )}
          </g>
        ))}
        <g className="hero-particles" fill="#C8F25A">
          {ROUTES.map((d, i) => (
            <circle key={i} r="1.8" opacity="0">
              <animate
                attributeName="opacity"
                values="0;1;1;0"
                keyTimes="0;0.1;0.85;1"
                dur={`${6 + (i % 5)}s`}
                begin={`${(i * 0.7).toFixed(1)}s`}
                repeatCount="indefinite"
              />
              <animateMotion
                path={d}
                dur={`${6 + (i % 5)}s`}
                begin={`${(i * 0.7).toFixed(1)}s`}
                repeatCount="indefinite"
              />
            </circle>
          ))}
        </g>
      </svg>

      <aside
        aria-label="Ledger, illustrative demo data"
        className="hero-ledger border-l border-[#252A33] pl-4 font-mono text-[0.6875rem] text-[#8A93A3]"
      >
        <p className="mb-3 text-[0.625rem] tracking-[0.08em] uppercase">
          Illustrative demo data · USD
        </p>
        <ol className="flex flex-col">
          {LEDGER_LINES.map((line, i) => (
            <li
              key={line.source}
              className="ledger-line flex flex-col border-b border-[#252A33] py-1.5"
              style={{ animationDelay: `${0.4 + i * 0.35}s` }}
            >
              <span className="leading-snug">{line.source}</span>
              <span className="text-right text-[0.8125rem] text-[#E9ECEF] tabular-nums">
                {formatAmount(line.amount)}
              </span>
            </li>
          ))}
        </ol>
        <p className="mt-2 flex justify-between text-[#E9ECEF]">
          <span>Total</span>
          <span className="text-[0.8125rem] tabular-nums">{formatCents(total)}</span>
        </p>
      </aside>
    </div>
  );
}
