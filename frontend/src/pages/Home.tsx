import { ArrowRight, Check, Minus } from "lucide-react";
import { useState } from "react";
import { Waterfall } from "../charts/index.ts";
import { Chip, EvidenceChip } from "../components/chips.tsx";
import { Tabs, TabPanel } from "../components/Tabs.tsx";
import { BookDemo } from "./home/BookDemo.tsx";
import { Chapters } from "./home/Chapters.tsx";
import { MarketingFooter, MarketingNav } from "./home/Chrome.tsx";
import { DEMO_MONTHS, LATEST_MONTH, monthSteps } from "./home/demoData.ts";
import { HeroGraph } from "./home/HeroGraph.tsx";
import { ProviderName } from "../components/ProviderLogo.tsx";

const PROOF = ["Read-only connection", "No proxy, no SDK", "Every number shows its evidence"];

const SLIPS = [
  { name: "OpenAI", line: "API usage · monthly invoice", r: "-3deg" },
  { name: "Anthropic", line: "Console usage · card charge", r: "2deg" },
  { name: "GitHub Copilot", line: "Business seats · annual", r: "-1.5deg" },
  { name: "Cursor", line: "Team plan · per seat", r: "3deg" },
  { name: "Cloud marketplace", line: "Model hosting · bundled in cloud bill", r: "-2.5deg" },
  { name: "Expense reports", line: "ChatGPT Plus · reimbursed", r: "1.5deg" },
];

// "Available": validated on a real account (totals match its billed spend, or seats / directory
// match its console). "Beta": not yet. Keep in step with PROVIDER_STATUS in the backend.
const INTEGRATIONS: [string, "Available" | "Beta" | "Planned"][] = [
  ["OpenAI", "Beta"],
  ["Anthropic", "Beta"],
  ["GitHub Copilot", "Beta"],
  ["Cursor", "Beta"],
  ["Azure OpenAI", "Beta"],
  ["AWS Bedrock", "Beta"],
  ["Google Vertex AI", "Beta"],
  ["Google Workspace (directory)", "Beta"],
  ["CSV upload (spend)", "Planned"],
];

const WORKSPACES: [string, string, string, string][] = [
  [
    "Visibility",
    "Which AI tools, models and keys are in use?",
    "Inventory · Asset Graph · Integration health",
    "In development",
  ],
  [
    "Adoption",
    "Who uses AI, and which seats sit idle?",
    "Active users · Seat utilization · Model adoption",
    "Planned",
  ],
  [
    "Cost",
    "What did AI cost, and why did it change?",
    "Cost explorer · Change explanation · Forecast · Budgets",
    "Planned",
  ],
  [
    "ROI",
    "What does each AI dollar return?",
    "Unit metrics · Assumptions · Measured vs estimated",
    "Planned",
  ],
  [
    "Control",
    "What keeps AI spend in check?",
    "Budgets and limits · App registry · Audit log",
    "Planned",
  ],
  [
    "Optimization",
    "Where can we spend less for the same result?",
    "Recommendations · Model comparison",
    "Planned",
  ],
];

const USE_CASES = [
  {
    id: "ai-native",
    label: "AI-native companies",
    title: "Know the AI cost of every feature you ship.",
    points: [
      "Cost of goods sold per feature, project and customer-facing app",
      "Model mix and price changes explained month over month",
      "Forecasts that warn before month-end, not after",
    ],
  },
  {
    id: "saas",
    label: "SaaS teams adding AI",
    title: "Put a budget around AI before it becomes a line item nobody owns.",
    points: [
      "Budgets by department, team and project",
      "Alerts when spend moves faster than expected",
      "One USD ledger for finance, across every provider",
    ],
  },
  {
    id: "eng-leaders",
    label: "Engineering leaders",
    title: "See whether coding-assistant seats are used.",
    points: [
      "Seat utilization by team, with last-activity evidence",
      "Idle seats to reclaim, with the savings formula shown",
      "Which models engineers actually rely on",
    ],
  },
] as const;

const FAQ: [string, string][] = [
  [
    "What access does Cairn need?",
    "Read-only access to usage and billing data: an admin or usage API key for each provider, or a CSV export. Cairn never needs write access, and it never sits in the path of your API calls.",
  ],
  [
    "Does Cairn see our prompts or responses?",
    "No. Cairn collects usage and cost metadata only: which model, how many tokens, what it cost, and which key, team or project it belongs to. Prompts, responses and source code are never collected.",
  ],
  [
    "How long is data kept?",
    "The planned default is 13 months of usage and cost history, configurable per organization.",
  ],
  [
    "Which currency does Cairn use?",
    "US dollars, everywhere. Amounts are never converted to another currency.",
  ],
  [
    "How is Cairn priced?",
    "We are setting pricing together with our design partners, so there is no public price list yet.",
  ],
  [
    "Which providers are supported?",
    "None are available yet. OpenAI and Anthropic come first, followed by GitHub Copilot, Cursor and the cloud AI platforms. Each is tested against a real account before we call it available.",
  ],
];

function Container({
  children,
  className = "",
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return <div className={`mx-auto w-full max-w-[1200px] px-6 ${className}`}>{children}</div>;
}

export function Home() {
  const [month, setMonth] = useState(LATEST_MONTH.id);
  const [useCase, setUseCase] = useState<(typeof USE_CASES)[number]["id"]>("ai-native");
  const demoMonth = DEMO_MONTHS.find((m) => m.id === month) ?? LATEST_MONTH;
  const activeCase = USE_CASES.find((u) => u.id === useCase) ?? USE_CASES[0];

  return (
    <div data-theme="dark" className="bg-page">
      <MarketingNav />
      <main id="content">
        {/* 1. Hero */}
        <section
          aria-labelledby="hero-title"
          className="relative overflow-hidden bg-[radial-gradient(ellipse_at_70%_30%,#16203A_0%,#0F1522_45%,#0B0D10_100%)] pt-28 pb-20"
        >
          <Container className="grid grid-cols-1 items-center gap-12 lg:grid-cols-[5fr_7fr]">
            <div className="flex flex-col gap-6">
              <p className="eyebrow">AI Spend Intelligence</p>
              <h1 id="hero-title" className="display text-[clamp(3rem,6vw,4.5rem)]">
                Know what every AI dollar buys.
              </h1>
              <p className="max-w-md text-base text-muted">
                Cairn brings every AI provider, seat and API key into one USD ledger, then explains
                where the money goes and why it changed.
              </p>
              <div className="flex flex-wrap gap-3">
                <a
                  href="#book"
                  className="inline-flex h-11 items-center gap-2 rounded-[2px] bg-accent px-5 text-sm font-medium text-on-accent hover:brightness-95"
                >
                  Book a demo <ArrowRight aria-hidden="true" className="size-4" />
                </a>
                <a
                  href="#chapters"
                  className="inline-flex h-11 items-center rounded-[2px] border border-line px-5 text-sm text-fg hover:bg-hover"
                >
                  See how it works
                </a>
              </div>
              <ul className="flex flex-wrap gap-2" aria-label="Principles">
                {PROOF.map((p) => (
                  <li
                    key={p}
                    className="inline-flex items-center gap-1.5 rounded-full border border-line px-3 py-1 text-xs text-muted"
                  >
                    <Check aria-hidden="true" className="size-3.5 text-accent-text" /> {p}
                  </li>
                ))}
              </ul>
            </div>
            <HeroGraph />
          </Container>
        </section>

        {/* 2. Problem */}
        <section aria-labelledby="problem-title" className="border-t border-line py-24">
          <Container className="grid grid-cols-1 gap-12 lg:grid-cols-2">
            <div className="flex flex-col gap-6">
              <h2 id="problem-title" className="display text-5xl">
                Your AI bill arrives in pieces.
              </h2>
              <ul className="flex flex-col gap-4 text-[0.9375rem] text-muted">
                <li>
                  <strong className="font-medium text-fg">
                    Spread across providers and cards.
                  </strong>{" "}
                  API invoices, seat licences, cloud bills and expense reports, each in its own
                  format.
                </li>
                <li>
                  <strong className="font-medium text-fg">Missing the who and the why.</strong> A
                  provider invoice says which model. It doesn't say which team, project or feature.
                </li>
                <li>
                  <strong className="font-medium text-fg">Found out at month-end.</strong> A spike
                  shows up when the invoice arrives, weeks after anyone could have acted on it.
                </li>
              </ul>
            </div>
            <ul
              aria-label="Examples of separate AI bills"
              className="grid grid-cols-2 gap-3 self-center"
            >
              {SLIPS.map((s) => (
                <li
                  key={s.name}
                  className="slip rounded-[2px] border border-line bg-surface p-3 font-mono text-xs"
                  style={{ "--slip-r": s.r } as React.CSSProperties}
                >
                  <p className="text-fg">{s.name}</p>
                  <p className="mt-1 text-muted">{s.line}</p>
                </li>
              ))}
            </ul>
          </Container>
        </section>

        {/* 3. Six chapters */}
        <section
          id="chapters"
          aria-labelledby="chapters-title"
          className="scroll-mt-16 border-t border-line py-24"
        >
          <Container>
            <p className="eyebrow">The product</p>
            <h2 id="chapters-title" className="display mt-3 mb-14 max-w-2xl text-5xl">
              From scattered bills to decisions, in six steps.
            </h2>
            <Chapters />
          </Container>
        </section>

        {/* 4. Signature demo, on paper */}
        <section data-theme="paper" aria-labelledby="why-title" className="bg-page py-24">
          <Container className="grid grid-cols-1 gap-12 lg:grid-cols-[1fr_1.2fr]">
            <div className="flex flex-col gap-5">
              <p className="eyebrow">Signature view</p>
              <h2 id="why-title" className="display text-5xl">
                Why did spend change?
              </h2>
              <p className="text-[0.9375rem] text-muted">
                Every change in spend splits into four causes: more usage, a different mix of
                models, new prices, and models you didn't use before. The parts always add up to the
                total, to the cent.
              </p>
              <div role="group" aria-label="Choose a demo month" className="flex gap-2">
                {DEMO_MONTHS.map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    aria-pressed={month === m.id}
                    onClick={() => setMonth(m.id)}
                    className={`h-9 rounded-[2px] border px-3 text-sm ${month === m.id ? "border-fg bg-fg text-page" : "border-line text-fg hover:bg-hover"}`}
                  >
                    {m.label}
                  </button>
                ))}
              </div>
            </div>
            <div className="flex flex-col gap-4 rounded-[6px] border border-line bg-raised/40 p-6">
              <p className="flex items-center gap-2 text-sm font-medium">
                {demoMonth.previousLabel} → {demoMonth.label} <EvidenceChip evidence="demo" />
              </p>
              <Waterfall
                key={demoMonth.id}
                steps={monthSteps(demoMonth)}
                label={`Why spend changed from ${demoMonth.previousLabel} to ${demoMonth.label}, demo data`}
              />
              <p className="border-t border-line pt-4 text-[0.9375rem]" aria-live="polite">
                {demoMonth.sentence}
              </p>
            </div>
          </Container>
        </section>

        {/* 5. How it works, on paper */}
        <section
          id="how"
          data-theme="paper"
          aria-labelledby="how-title"
          className="scroll-mt-16 border-t border-line bg-page py-24"
        >
          <Container>
            <p className="eyebrow">How it works</p>
            <h2 id="how-title" className="display mt-3 text-5xl">
              Connect. Normalize. Act.
            </h2>
            <ol className="mt-12 grid grid-cols-1 border-y border-line md:grid-cols-3">
              {[
                [
                  "Connect",
                  "Add read-only API keys or upload a CSV. No proxy in front of your AI traffic, no SDK in your code.",
                ],
                [
                  "Normalize",
                  "Every source lands in one USD ledger with canonical model names and your attribution rules: key → project → team.",
                ],
                [
                  "Act",
                  "Explain changes, set budgets and alerts, forecast month-end, and act on recommendations that show their working.",
                ],
              ].map(([t, d], i) => (
                <li
                  key={t}
                  className="flex flex-col gap-3 border-line py-8 md:border-l md:px-8 md:first:border-l-0 md:first:pl-0"
                >
                  <span className="num text-xs text-muted">{String(i + 1).padStart(2, "0")}</span>
                  <h3 className="text-xl font-semibold">{t}</h3>
                  <p className="text-[0.9375rem] text-muted">{d}</p>
                </li>
              ))}
            </ol>
            <h3 className="mt-14 text-sm font-medium">Integrations</h3>
            <p className="mt-1 text-sm text-muted">
              Cairn is pre-release. A connector is marked available only after it has been validated
              on a real account, with its totals matching that account's billed spend. Beta
              connectors are built from the provider's documentation and are waiting for that check.
            </p>
            <ul className="mt-5 grid grid-cols-1 gap-x-8 sm:grid-cols-2 lg:grid-cols-3">
              {INTEGRATIONS.map(([name, status]) => (
                <li
                  key={name}
                  className="flex items-center justify-between border-b border-line py-3 text-sm"
                >
                  <ProviderName provider={name} size={18} reserve />
                  <Chip>{status}</Chip>
                </li>
              ))}
            </ul>
          </Container>
        </section>

        {/* 6. Workspaces index */}
        <section
          id="workspaces"
          aria-labelledby="ws-title"
          className="scroll-mt-16 border-t border-line py-24"
        >
          <Container>
            <p className="eyebrow">Workspaces</p>
            <h2 id="ws-title" className="display mt-3 mb-10 text-5xl">
              Six questions, one ledger.
            </h2>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[720px] text-left text-sm">
                <thead className="text-xs tracking-[0.08em] text-muted uppercase">
                  <tr>
                    {["Workspace", "Question it answers", "Key views", "Status"].map((h) => (
                      <th
                        key={h}
                        scope="col"
                        className="border-b border-line py-3 pr-6 font-normal"
                      >
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {WORKSPACES.map(([name, q, views, status]) => (
                    <tr key={name} className="transition-colors hover:bg-hover">
                      <th scope="row" className="border-b border-line py-4 pr-6 font-medium">
                        {name}
                      </th>
                      <td className="border-b border-line py-4 pr-6">{q}</td>
                      <td className="border-b border-line py-4 pr-6 text-muted">{views}</td>
                      <td className="border-b border-line py-4">
                        <Chip>{status}</Chip>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Container>
        </section>

        {/* 7. Use cases */}
        <section aria-labelledby="uc-title" className="border-t border-line py-24">
          <Container className="flex flex-col gap-8">
            <div>
              <p className="eyebrow">Use cases</p>
              <h2 id="uc-title" className="display mt-3 text-5xl">
                Built for teams that ship with AI.
              </h2>
            </div>
            <Tabs
              tabs={USE_CASES}
              value={useCase}
              onChange={setUseCase}
              label="Use cases"
              idPrefix="usecase"
            />
            <TabPanel idPrefix="usecase" value={useCase}>
              <div className="grid grid-cols-1 gap-8 md:grid-cols-2">
                <p className="display text-3xl">{activeCase.title}</p>
                <ul className="flex flex-col gap-3 text-[0.9375rem]">
                  {activeCase.points.map((p) => (
                    <li key={p} className="flex gap-3 border-b border-line pb-3">
                      <Check
                        aria-hidden="true"
                        className="mt-0.5 size-4 shrink-0 text-accent-text"
                      />
                      {p}
                    </li>
                  ))}
                </ul>
              </div>
            </TabPanel>
          </Container>
        </section>

        {/* 8. Trust & security */}
        <section
          id="security"
          data-theme="paper"
          aria-labelledby="sec-title"
          className="scroll-mt-16 bg-page py-24"
        >
          <Container className="flex flex-col gap-10">
            <div>
              <p className="eyebrow">Trust and security</p>
              <h2 id="sec-title" className="display mt-3 text-5xl">
                Metadata in. Never your prompts.
              </h2>
            </div>
            <div className="grid grid-cols-1 border-y border-line md:grid-cols-2">
              <div className="py-8 md:pr-8">
                <h3 className="mb-4 font-semibold">What we collect</h3>
                <ul className="flex flex-col gap-2.5 text-[0.9375rem]">
                  {[
                    "Usage: model, tokens, requests, by day",
                    "Cost in USD, as reported by the provider",
                    "Which API key, seat, team or project it belongs to",
                    "Your directory: people, teams and departments",
                  ].map((x) => (
                    <li key={x} className="flex gap-3">
                      <Check aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-good" />
                      {x}
                    </li>
                  ))}
                </ul>
              </div>
              <div className="border-line py-8 md:border-l md:pl-8">
                <h3 className="mb-4 font-semibold">What we never collect</h3>
                <ul className="flex flex-col gap-2.5 text-[0.9375rem]">
                  {[
                    "Prompts or completions",
                    "Model responses or embeddings",
                    "Source code",
                    "Files or documents sent to models",
                  ].map((x) => (
                    <li key={x} className="flex gap-3">
                      <Minus aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-critical" />
                      {x}
                    </li>
                  ))}
                </ul>
              </div>
            </div>
            <ul className="grid grid-cols-1 gap-6 text-[0.9375rem] md:grid-cols-3">
              <li>
                <strong className="block font-semibold">Read-only by design</strong>
                <span className="text-muted">
                  Connectors ask for usage and billing access only. Cairn records decisions; it
                  never changes your seats, keys or routing.
                </span>
              </li>
              <li>
                <strong className="block font-semibold">Isolated per organization</strong>
                <span className="text-muted">
                  Each organization's data is separated in the database itself (row-level security),
                  and tested on every change.
                </span>
              </li>
              <li>
                <strong className="block font-semibold">Every change audited</strong>
                <span className="text-muted">
                  An append-only audit log records who changed what, and when. It cannot be edited
                  from the application.
                </span>
              </li>
            </ul>
            <p className="text-sm text-muted">
              We hold no security certifications yet and will list them here only once they are
              real. Security documentation is available on request.
            </p>
          </Container>
        </section>

        {/* 9. Design partners */}
        <section
          id="partners"
          aria-labelledby="dp-title"
          className="scroll-mt-16 border-t border-line py-24"
        >
          <Container className="grid grid-cols-1 gap-12 lg:grid-cols-[1.2fr_1fr]">
            <div className="flex flex-col gap-5">
              <p className="eyebrow">Design partner program</p>
              <h2 id="dp-title" className="display text-5xl">
                We're onboarding a small group of design partners.
              </h2>
              <p className="text-[0.9375rem] text-muted">
                No logo wall here: Cairn is new, and we'd rather show you the product than claim
                customers. Design partners shape what we build next.
              </p>
            </div>
            <div className="grid grid-cols-1 gap-8 sm:grid-cols-2">
              <div>
                <h3 className="mb-3 font-semibold">What you get</h3>
                <ul className="flex flex-col gap-2 text-sm text-muted">
                  <li>Early access to every workspace</li>
                  <li>A direct line to the people building it</li>
                  <li>Your workflows shaping the roadmap</li>
                  <li>Design-partner pricing</li>
                </ul>
              </div>
              <div>
                <h3 className="mb-3 font-semibold">What we ask</h3>
                <ul className="flex flex-col gap-2 text-sm text-muted">
                  <li>Read-only access to one or two providers</li>
                  <li>A 30-minute call every two weeks</li>
                  <li>Honest feedback, especially when we're wrong</li>
                </ul>
              </div>
            </div>
          </Container>
        </section>

        {/* 10. FAQ */}
        <section
          id="faq"
          aria-labelledby="faq-title"
          className="scroll-mt-16 border-t border-line py-24"
        >
          <Container className="grid grid-cols-1 gap-10 lg:grid-cols-[1fr_2fr]">
            <h2 id="faq-title" className="display text-5xl">
              Questions
            </h2>
            <div className="border-t border-line">
              {FAQ.map(([q, a]) => (
                <details key={q} className="group border-b border-line">
                  <summary className="flex cursor-pointer list-none items-center justify-between gap-4 py-4 text-[0.9375rem] font-medium [&::-webkit-details-marker]:hidden">
                    {q}
                    <span
                      aria-hidden="true"
                      className="text-muted transition-transform group-open:rotate-45"
                    >
                      +
                    </span>
                  </summary>
                  <p className="pb-5 text-[0.9375rem] text-muted">{a}</p>
                </details>
              ))}
            </div>
          </Container>
        </section>

        {/* 11. Final CTA */}
        <section
          id="book"
          aria-labelledby="book-title"
          className="scroll-mt-16 border-t border-line bg-surface py-24"
        >
          <Container className="grid grid-cols-1 gap-12 lg:grid-cols-[1fr_1.3fr]">
            <div className="flex flex-col gap-4">
              <h2 id="book-title" className="display text-5xl">
                See it with your own numbers.
              </h2>
              <p className="text-[0.9375rem] text-muted">
                Book a 30-minute demo. We'll walk through the product and talk about whether a
                design partnership fits.
              </p>
            </div>
            <BookDemo />
          </Container>
        </section>
      </main>
      <MarketingFooter />
    </div>
  );
}
