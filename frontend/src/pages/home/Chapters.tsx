import { useEffect, useRef, useState } from "react";
import { seriesColor, StackedColumns, Waterfall, Meter } from "../../charts/index.ts";
import { EvidenceChip, StatusChip } from "../../components/chips.tsx";
import { formatAmount } from "../../lib/money.ts";
import { COST_DAYS, LATEST_MONTH, monthSteps } from "./demoData.ts";

type Chapter = {
  id: string;
  name: string;
  claim: string;
  detail: string;
  Art: () => React.ReactElement;
};

function Caption() {
  return (
    <p className="mt-4 flex items-center gap-2 text-xs text-muted">
      <EvidenceChip evidence="demo" /> Illustrative demo data, built with Cairn's own components.
    </p>
  );
}

function DiscoverArt() {
  const rows: [string, string][] = [
    ["AI providers", "3"],
    ["Models in use", "6"],
    ["Apps and projects", "5"],
    ["API keys", "14"],
    ["Coding-assistant seats", "120"],
  ];
  return (
    <dl className="divide-y divide-line border-y border-line">
      {rows.map(([k, v]) => (
        <div key={k} className="flex items-baseline justify-between py-2.5 text-sm">
          <dt className="text-muted">{k}</dt>
          <dd className="num text-lg">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

function AdoptionArt() {
  const seats = Array.from({ length: 60 }, (_, i) => (i * 37) % 60 >= 14);
  const active = seats.filter(Boolean).length;
  return (
    <div>
      <div
        role="img"
        aria-label={`${active} of 60 seats active in the last 30 days; ${60 - active} idle.`}
        className="grid grid-cols-12 gap-1.5"
      >
        {seats.map((on, i) => (
          <span
            key={i}
            className="aspect-square rounded-[2px]"
            style={{ background: on ? "var(--c-series-1)" : "var(--c-line)" }}
          />
        ))}
      </div>
      <ul className="mt-3 flex gap-4 text-xs text-muted">
        <li className="flex items-center gap-1.5">
          <span aria-hidden="true" className="size-2.5 rounded-[2px] bg-series-1" />
          Active in the last 30 days ({active})
        </li>
        <li className="flex items-center gap-1.5">
          <span aria-hidden="true" className="size-2.5 rounded-[2px] bg-line" />
          No activity for 30+ days ({60 - active})
        </li>
      </ul>
    </div>
  );
}

function CostArt() {
  const series = ["OpenAI", "Anthropic", "Google"].map((p, i) => ({
    key: p,
    label: p,
    color: seriesColor(i),
  }));
  return (
    <div className="flex flex-col gap-4">
      <ul className="flex gap-4 text-xs text-muted">
        {series.map((s) => (
          <li key={s.key} className="flex items-center gap-1.5">
            <span
              aria-hidden="true"
              className="size-2.5 rounded-[2px]"
              style={{ background: s.color }}
            />
            {s.label}
          </li>
        ))}
      </ul>
      <StackedColumns
        data={COST_DAYS}
        series={series}
        height={200}
        label="Daily spend by provider over two weeks, illustrative"
      />
      <div className="flex flex-col gap-1.5 text-sm">
        <span className="flex justify-between">
          <span>Product department budget</span>
          <span className="num">92% used</span>
        </span>
        <Meter ratio={0.92} label="Product department: 92% of the monthly budget used" />
      </div>
    </div>
  );
}

function ValueArt() {
  const nov = LATEST_MONTH;
  return (
    <Waterfall
      steps={monthSteps(nov)}
      label="Why spend changed from October to November, illustrative"
    />
  );
}

function ControlArt() {
  return (
    <div className="flex flex-col gap-4">
      <div className="border border-warning/50 bg-warning/10 px-3 py-2.5">
        <StatusChip status="warning" label="Unapproved app: an AI note-taker with 9 users" />
        <p className="mt-1 pl-5.5 text-xs text-muted">Not in the app registry. Owner: unknown.</p>
      </div>
      <ol className="flex flex-col divide-y divide-line border-y border-line font-mono text-xs">
        {[
          ["09:14", "budget.updated", "Product · $18,000 → $20,000"],
          ["09:02", "alert.acknowledged", "Anomaly · Eng-Data"],
          ["08:47", "app.flagged", "AI note-taker · unapproved"],
        ].map(([t, a, s]) => (
          <li key={a} className="grid grid-cols-[3rem_9rem_1fr] gap-2 py-2">
            <span className="text-muted">{t}</span>
            <span>{a}</span>
            <span className="truncate text-muted">{s}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}

function OptimizeArt() {
  const items = [
    {
      title: "Reclaim 14 unused coding-assistant seats",
      formula: "14 seats × $19.00 / month",
      amount: "266.00",
    },
    {
      title: "Route short support replies to a smaller model",
      formula: "41% of calls × $0.0062 saved per call",
      amount: "1840.00",
    },
    { title: "Revoke 3 idle API keys", formula: "No spend, but open access", amount: "0.00" },
  ];
  return (
    <div className="flex flex-col gap-3">
      <ul className="flex flex-col divide-y divide-line border-y border-line">
        {items.map((i) => (
          <li key={i.title} className="flex flex-col gap-0.5 py-2.5">
            <span className="flex justify-between gap-3 text-sm">
              {i.title}
              <span className="num shrink-0">{formatAmount(i.amount)}/mo</span>
            </span>
            <span className="num text-xs text-muted">{i.formula}</span>
          </li>
        ))}
      </ul>
      <p className="flex items-center gap-2 text-sm">
        <EvidenceChip evidence="estimated" method="Each line shows its formula and inputs." />{" "}
        Estimated savings: <span className="num">$2,106.00 / month</span>
      </p>
      <p className="text-xs text-muted">
        Cairn records decisions. It never changes seats, keys or routing by itself.
      </p>
    </div>
  );
}

const DISCOVER: Chapter = {
  id: "discover",
  name: "Discover",
  claim: "See every AI tool, model and key in one place.",
  detail:
    "Connect providers read-only. Cairn builds an inventory of what is in use, by whom, and for what.",
  Art: DiscoverArt,
};

const CHAPTERS: Chapter[] = [
  DISCOVER,
  {
    id: "adoption",
    name: "Adoption",
    claim: "Know who actually uses what you pay for.",
    detail: "Active users by department and idle seats, each with the evidence behind it.",
    Art: AdoptionArt,
  },
  {
    id: "cost",
    name: "Cost",
    claim: "One USD ledger across every provider.",
    detail:
      "Daily spend by provider, model, team and project, with budgets that warn before month-end.",
    Art: CostArt,
  },
  {
    id: "value",
    name: "Value",
    claim: "Explain every change in spend.",
    detail:
      "Each change splits into volume, mix, price and new models. The parts always add up to the total.",
    Art: ValueArt,
  },
  {
    id: "control",
    name: "Control",
    claim: "Catch unapproved tools and runaway budgets.",
    detail: "An app registry, budget alerts and an audit log of every change.",
    Art: ControlArt,
  },
  {
    id: "optimize",
    name: "Optimize",
    claim: "Spend less for the same result.",
    detail:
      "Recommendations with their formula, inputs and sources. Savings are labelled as estimates.",
    Art: OptimizeArt,
  },
];

/** Six chapters. On wide screens the art panel stays pinned and swaps as you scroll;
 *  on small screens each chapter shows its own art inline. */
export function Chapters() {
  const [active, setActive] = useState(0);
  const refs = useRef<(HTMLElement | null)[]>([]);

  useEffect(() => {
    if (typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) setActive(Number((entry.target as HTMLElement).dataset.index));
        }
      },
      { rootMargin: "-45% 0px -45% 0px" },
    );
    refs.current.forEach((el) => el && observer.observe(el));
    return () => observer.disconnect();
  }, []);

  const current = CHAPTERS[active] ?? DISCOVER;
  const ActiveArt = current.Art;
  return (
    <div className="grid grid-cols-1 gap-10 lg:grid-cols-[10rem_1fr_1.15fr]">
      <nav aria-label="Chapters" className="hidden lg:block">
        <ol className="sticky top-28 flex flex-col gap-1 text-sm">
          {CHAPTERS.map((c, i) => (
            <li key={c.id}>
              <a
                href={`#chapter-${c.id}`}
                aria-current={active === i ? "step" : undefined}
                className={`flex items-center gap-3 py-1 transition-colors duration-[120ms] ${active === i ? "text-fg" : "text-muted hover:text-fg"}`}
              >
                <span className="num text-xs">{String(i + 1).padStart(2, "0")}</span>
                {c.name}
              </a>
            </li>
          ))}
        </ol>
      </nav>
      <div className="flex flex-col">
        {CHAPTERS.map((c, i) => (
          <article
            key={c.id}
            id={`chapter-${c.id}`}
            data-index={i}
            ref={(el) => {
              refs.current[i] = el;
            }}
            className="flex scroll-mt-24 flex-col justify-center gap-3 border-t border-line py-12 lg:min-h-[70vh] lg:py-0"
          >
            <p className="eyebrow">
              {String(i + 1).padStart(2, "0")} · {c.name}
            </p>
            <h3 className="display text-4xl">{c.claim}</h3>
            <p className="max-w-md text-[0.9375rem] text-muted">{c.detail}</p>
            <div className="mt-6 lg:hidden">
              <c.Art />
              <Caption />
            </div>
          </article>
        ))}
      </div>
      <div className="hidden lg:block">
        <div className="sticky top-28 rounded-[6px] border border-line bg-surface p-6">
          <p className="eyebrow mb-5">What you'll see · {current.name}</p>
          <div key={active} className="chapter-art">
            <ActiveArt />
          </div>
          <Caption />
        </div>
      </div>
    </div>
  );
}
