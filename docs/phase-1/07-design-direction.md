# 07 — UI/UX Design Direction: "AI Operations Command Center"

---

## 1. Design thesis

> **A command center that reads like a ledger.**
> The *Command Center* half brings depth, live signals and a network you can explore, for the CTO.
> The *Ledger* half brings editorial precision, tabular numbers and visible evidence, for the CFO.

Our buyer is a CTO and CFO pair. Pure "sci-fi command center" looks unserious to finance. Pure "spreadsheet" looks like a commodity to engineering.
The identity holds both: **dark operational surfaces for exploring, warm paper surfaces for explaining and reporting.**

---

## 2. Homepage creative concepts

### Concept A — "The Living Ledger" ★ Recommended
**Hero:** On deep navy, a quiet constellation of ~60 nodes (providers, models, apps, teams, people) slowly settles into place.
Thin lime particles flow along the edges toward a single vertical **ledger column** on the right, which tallies spend in USD line by line
(`OpenAI · gpt-x · Support Assistant ... $3,010.00`). The ledger column is labelled *Illustrative demo data*.
The headline sits left: **"Know what every AI dollar buys."**
**Scroll:** The graph stays pinned and **changes its form** through six chapters, one per workspace:
1. *Discover*: nodes light up by type, and a count of assets is tallied.
2. *Adoption*: people nodes glow by activity. Inactive seats dim.
3. *Cost*: edge thickness becomes spend. A budget ring forms around one department.
4. *ROI / value*: a node's spend unfolds into the **volume / mix / price waterfall**.
5. *Control*: an unapproved app node gets a warning outline and an audit entry slides in.
6. *Optimize*: idle seats collapse, and a savings tally counts up, with its assumptions listed underneath.
Then the page **turns to warm paper**: editorial sections explain *how* it works, with the precision of an annual report.

**Why it wins:** The hero *is* the product (the Asset Graph flowing into the ledger). It is not decoration. It shows both halves of the thesis. It is hard to mistake for a template. Each chapter maps 1:1 to a workspace, so the scroll *is* the product tour.

### Concept B — "The Annual Report"
Warm paper first. Big serif numerals. The hero is a stack of messy provider invoices that, as you scroll, **sort themselves** into one clean ledger table.
Very credible to finance, and distinctive. Weaker wow moment for engineering buyers, and it sells "reporting" rather than "operations".

### Concept C — "Night Shift Control Room"
Full-bleed dark, a 3D-tilted command-center UI, a live event ticker, radar rings.
Big first impression, but it falls into the "dashboard screenshot hero" formula. It needs WebGL weight that hurts LCP, and finance buyers read it as hype.

**Decision:** Concept A, borrowing B's paper editorial sections for the explanation half of the page.

---

## 3. Homepage section order & behavior

| # | Section | Content | Interaction |
|---|---|---|---|
| 0 | **Nav** | Wordmark · Product · How it works · Security · Design partners · Docs · `Sign in` · **`Book a demo`** | Transparent over the hero, then a solid graphite bar after 80px. Skip-link first. |
| 1 | **Hero** | Eyebrow "AI SPEND INTELLIGENCE" · H1 · one sentence of supporting copy · `Book a demo` (primary lime) + `See how it works` (secondary, scrolls) · 3 proof chips: *Read-only connection* · *No proxy, no SDK* · *Every number shows its evidence* | Graph nodes respond to hover and focus (tooltip with type + demo spend). Particles flow toward the ledger. Pauses when off-screen. |
| 2 | **The problem** | "Your AI bill arrives in fifteen pieces." Fragmented invoice slips (provider names as plain text) drift into misalignment. Three short statements of pain, with **no invented statistics**. | Slips fan out on scroll. |
| 3 | **Six chapters** (pinned) | Discover → Adoption → Cost → Value → Control → Optimize. Each has a 1-line claim, 2 lines of detail, and a "what you'll see" UI fragment. | Pinned graph changes form. Chapter index rail on the left (clickable, keyboard-navigable). |
| 4 | **Signature demo: "Why did spend change?"** | Interactive waterfall on paper: pick a demo month and see volume / mix / price / new effects plus the generated sentence. | Real component, demo data, clearly labelled. |
| 5 | **How it works** | 3 steps on paper: **Connect** (read-only keys, CSV) → **Normalize** (one USD ledger, canonical models, attribution rules) → **Act** (explain, alert, forecast, optimize). Integration list with honest status chips: *Available* / *Beta* / *Planned*. | Line-drawn pipeline animates once on enter. |
| 6 | **Workspaces index** | A 6-row **ledger-style table**, not cards: Workspace · Question it answers · Key views · Status. | Hovering a row previews a UI fragment. |
| 7 | **Use cases** (beachhead) | *AI-native companies:* COGS per feature and project. *SaaS teams adding AI:* budget control and explanation. *Engineering leaders:* coding-assistant seat utilization. | Tabs. |
| 8 | **Trust & security** | Two-column ledger: **What we collect** (usage and cost metadata) vs **What we never collect** (prompts, responses, source code). Read-only access, encryption, tenant isolation, audit log. Certifications listed **only once they are real**. Until then: "Security documentation available on request." | Static. |
| 9 | **Design partner program** | An honest replacement for fake logos: "We're onboarding a small group of design partners." What they get, what we ask. | CTA. |
| 10 | **FAQ** | Access scopes, data retention, USD-only, pricing approach. | Accordion (native `<details>`). |
| 11 | **Final CTA** | "Book a demo" form (name, work email, company, role, monthly AI spend band). | Inline validation. Success state. |
| 12 | **Footer** | Product · Company · Resources/Docs · Legal (Privacy, Terms, Security, DPA) · Contact. Links point to our own pages, which are placeholders until written. No invented addresses or registration numbers. | |

**Reduced motion / no JS:** The hero renders a **static SVG poster** of the composed graph and ledger, which is also the LCP element. Chapters stack vertically with static illustrations. Nothing important depends on animation.

**Performance budget:** LCP < 2.0s (4G). The hero graph is **custom lightweight SVG/canvas (no Cytoscape on marketing)** and loads after the poster. JS for the marketing route is ≤ 90 KB gzipped before hero enhancement. Fonts are subset, self-hosted and preloaded (2 files).

**SEO:** Pre-rendered HTML, semantic headings, meta and OG tags, JSON-LD `SoftwareApplication` (no fabricated ratings), sitemap, canonical URLs.

### Responsive
| Breakpoint | Layout |
|---|---|
| ≥ 1280 | 12-column grid, 1200px content, hero split 5/7 (copy / graph + ledger). |
| 768–1279 | Hero stacked: copy, then the graph at 16:10. The ledger column becomes a horizontal ticker under the graph. Chapters are pinned but shorter. |
| < 768 | No pinning. Each chapter has its own static or lightly animated fragment. The graph is reduced to ~20 nodes. Touch tooltips on tap. CTAs are full-width. |

### Asset requirements
Wordmark + logomark (SVG) · favicon set · OG/social images (1200×630) per page · hero poster SVG · 6 chapter UI fragments (built from real app components with demo data, then exported) · icon set (Lucide base plus ~12 custom glyphs for node types) · **no stock photography, no customer logos, no testimonials**. Provider names appear as **text**. Logos only if their trademark guidelines allow it.

---

## 4. Design tokens

### 4.1 Color

**Surfaces & ink**
| Token | Hex | Use |
|---|---|---|
| `graphite-950` | `#0B0D10` | App background (deepest) |
| `navy-900` | `#0F1522` | Primary dark surface, chart surface (dark) |
| `navy-800` | `#16203A` | Raised panels, popovers |
| `graphite-700` | `#252A33` | Hairlines, dividers (dark) |
| `slate-400` | `#8A93A3` | Secondary text (dark) |
| `ink-100` | `#E9ECEF` | Primary text (dark) |
| `paper-50` | `#F6F3EC` | Warm off-white surface, chart surface (light) |
| `paper-100` | `#ECE7DC` | Paper panels |
| `paper-300` | `#D9D2C3` | Hairlines (light) |
| `ink-900` | `#14161A` | Primary text (light) |
| `ink-600` | `#545A64` | Secondary text (light) |

**Accent: electric lime**, used sparingly for primary actions, focus rings, live signals and the brand mark. **It is never a data series.**
| Token | Hex | Use |
|---|---|---|
| `lime-400` | `#C8F25A` | Primary button and focus ring on dark. Particles. |
| `lime-700` | `#4A6600` | Accent text and links on paper (passes AA) |

**Categorical data palette (validated)**. Fixed order, never cycled. Red is excluded on purpose because it is reserved for status.
Validated with the colorblind-safety script against both surfaces: **all checks pass** (worst adjacent CVD ΔE 10.1 light / 11.4 dark).
| Slot | Hue | Light (on `paper-50`) | Dark (on `navy-900`) |
|---|---|---|---|
| 1 | blue | `#2F6FDE` | `#5B8DEF` |
| 2 | orange | `#C9661A` | `#D9822B` |
| 3 | teal | `#0E8C72` | `#1FA88C` |
| 4 | violet | `#7A55D6` | `#9C77E6` |
| 5 | magenta | `#C2417F` | `#DB5E9A` |
| 6 | ochre | `#8F6E00` | `#B8901A` |
More than 6 series → fold into "Other" or use small multiples.
Scatter-style charts (all pairs visible) are capped at 3 series.

**Status (reserved, always with icon + label):** good `#2FA36B` · warning `#D9A21E` · serious `#E0732E` · critical `#E5484D`.
**Sequential (magnitude, e.g. heatmaps):** a single blue ramp, light → dark.

### 4.2 Evidence grammar (signature system)
Every number and every mark shows how it is known:
| Evidence | Mark | Text |
|---|---|---|
| **Measured** | Solid fill / solid line | Plain figure |
| **Estimated** | 45° hatched fill / dashed line | Figure + `EST` chip. Tooltip shows method and assumptions. |
| **Demo** | Diagonal-stripe page banner "DEMO DATA" | Every figure carries the `DEMO` chip |
| **Stale** | Normal mark + amber clock | "Last synced 26h ago" |

### 4.3 Typography
| Role | Face | Notes |
|---|---|---|
| Display (marketing headlines, report titles, hero numbers) | **Instrument Serif** (OFL) | Editorial, finance-report feel. Used sparingly. |
| UI & body | **Geist** (OFL) | Clean grotesk. Tight, legible at small sizes. |
| Numbers, tables, code, IDs | **Geist Mono** (OFL), `font-variant-numeric: tabular-nums` | All money lines up in columns. |

Scale (rem, 16px base): 0.75 · 0.8125 · 0.875 (UI default) · 1 · 1.125 · 1.375 · 1.75 · 2.25 · 3 · 4.5 (marketing H1, clamp-fluid).
Line height: 1.5 body, 1.15 display. Letter-spacing −0.02em on display. +0.08em uppercase eyebrows.

### 4.4 Space, shape, depth, motion
- **Spacing:** 4px base. Steps 4, 8, 12, 16, 24, 32, 48, 64, 96, 128.
- **Grid:** app 12-column, 24px gutters. Marketing 12-column, 32px gutters.
- **Radius:** 2px (inputs, chips), 6px (panels, popovers), 999 (pills only). **Hairline-divided sections instead of cards everywhere.**
- **Depth:** three levels made with surface color plus one soft shadow (`0 8px 24px rgb(0 0 0 / .35)`) on popovers only. No glassmorphism. Optional subtle 1px top highlight on raised dark panels.
- **Motion:** 120ms (hover), 200ms (panels), 360ms (route/chapter). Easing `cubic-bezier(.2,.8,.2,1)`. Motion only to show causation (a value flows, a change unfolds). All of it is disabled under `prefers-reduced-motion`.

---

## 5. Application navigation & layout

```
┌──────────────┬──────────────────────────────────────────────────────────────────┐
│ ◆ Cairn      │ Acme Corp ▾   Nov 1 – Nov 30 ▾   [⌘K Search…]   ● Synced 12m  🔔 KR│
│              ├──────────────────────────────────────────────────────────────────┤
│ Overview     │                                                                  │
│ Asset Graph  │                         page content                             │
│              │                                                                  │
│ WORKSPACES   │                                                                  │
│ Visibility   │                                                                  │
│ Adoption     │                                                                  │
│ Cost         │                                                                  │
│ ROI          │                                                                  │
│ Control      │                                                                  │
│ Optimization │                                                                  │
│              │                                                                  │
│ Integrations │                                                                  │
│ Settings     │                                                                  │
└──────────────┴──────────────────────────────────────────────────────────────────┘
```
- Left rail 232px, collapsible to 64px (icon + tooltip). **Ten items, no nested menus.** Sub-views are tabs inside each workspace.
- Top bar: org switcher · **global date range** (shared by all views and kept in the URL) · ⌘K · **freshness pill** (worst freshness among relevant integrations, which opens Integration Health) · notifications · user.
- Every page header: title · the business question the page answers, as its subtitle · primary action · "View as table" toggle.
- Theme: dark is the default for the app. **Paper mode** is used for reports, exports and print, and can be chosen by the user.

---

## 6. Representative screens

### 6.1 Executive Overview
```
 Overview — "Where is AI money going, and is anything off?"
 ─────────────────────────────────────────────────────────────────────────────
  MONTH TO DATE      FORECAST (EST)         BUDGET           ATTRIBUTED
  $42,180.55         $61,400 ±$3.2k ┄┄      71% of $60,000   92% of spend
  ▲ 18% vs Oct       ⚠ 2% over budget       ▮▮▮▮▮▮▮▯▯▯        8% unattributed →
 ─────────────────────────────────────────────────────────────────────────────
  Daily spend by provider (stacked area, forecast hatched) │ Why did spend change?
  ▁▂▂▃▃▄▅▅▆▆▇▇█ ┄┄┄┄                                         │  Oct $11.2k ┃
                                                            │  +Volume  ███ +$2,989
                                                            │  +Mix     ▌   +$462
                                                            │  +New     █   +$759
                                                            │  Nov $15.4k ┃
 ─────────────────────────────────────────────────────────────────────────────
  Top movers (table)                │ Open alerts (2)       │ Savings found (EST)
  Support Assistant  +$3,010  ▲71%  │ ⚠ Anomaly: Eng-Data   │ $4,860 / mo
  Search Rerank      +$640    ▲22%  │ ⚠ Budget 90%: Product │ 14 unused seats →
 ─────────────────────────────────────────────────────────────────────────────
  Integrations: OpenAI ● 12m · Anthropic ● 14m · Copilot ● 6h · Cursor ◐ 26h stale
```

### 6.2 Cost explorer
Filter row (one line): provider · model · department · team · project · **group by** · interval.
Main: stacked bar or area by the group-by. Below it: a **ledger table** (sortable, tabular numerals, sparkline per row, input/output/cached split, evidence chip). A right-hand drawer opens the selected row's explanation waterfall and its attribution path ("API key `…a91f` → rule *Support keys* → Project Support Assistant → Team CX-AI").

### 6.3 Asset Graph
Full-bleed dark canvas. A left legend lets you toggle node types. The top shows a focus breadcrumb (`Org › Engineering › Platform team`). Edge width = spend in the period. Clicking a node opens a right panel (spend, trend, relationships, recent activity, "Open in Cost"). Keyboard: Tab through nodes in a ranked order, Enter to focus, Esc to go back. **A "List view" alternative is always available** (an accessible tree table).

### 6.4 Integration Health Center
A table: connector · status (● healthy / ◐ stale / ✕ failing) · last success · freshness vs SLA · records last sync · reconciliation delta for last month · actions (Sync now, Rotate key). The row drawer shows the sync-run timeline and redacted error details with a suggested fix.

### 6.5 Recommendation detail
```
 Reclaim 14 unused Copilot seats                         EST $266 / mo · High confidence
 ─────────────────────────────────────────────────────────────────────────────
 Formula     unused_seats × seat_price
 Inputs      unused_seats = 14   (no activity ≥ 30 days, source: GitHub Copilot, synced 6h ago)
             seat_price   = $19.00 / mo   (subscription "Copilot Business", entered by J. Doe)
 Evidence    [list of 14 people, last activity dates]
 This records a decision only. Cairn will not change any seats.
                                           [Dismiss…]  [Mark accepted]
```

---

## 7. Signature components (spec summary)

| # | Component | Key behavior |
|---|---|---|
| 1 | **AI Asset Graph** | Cytoscape.js, fcose layout. Spend-weighted edges. Focus/expand. Capped nodes with "+N more". List-view twin. |
| 2 | **Spend flow** | Sankey: provider → model → department → team (Recharts Sankey). Hover isolates a path. |
| 3 | **Model comparison lab** | Side-by-side table: catalog price (with source and date) vs *your* measured cost per 1M tokens, token mix and volume. Latency and quality columns stay empty with "Connect OTel / evals to measure" until that data exists. |
| 4 | **Activity timeline** | Vertical ledger of events: syncs, alerts, anomalies, config changes, recommendation actions. Filterable. |
| 5 | **Anomaly visualization** | Line with an expected band (median ± k·MAD, shaded). Anomaly points ringed. Click opens that day's explanation. |
| 6 | **Agent trace viewer** (post-MVP) | Waterfall of spans with cost and token badges per span. |
| 7 | **Executive dashboard** | §6.1. |
| 8 | **Command palette** | ⌘K / Ctrl-K. Entities, pages, actions ("Create budget for…"). Recent items. Fully keyboard-driven. Results limited to the user's permissions. |
| 9 | **Integration health center** | §6.4. |
| 10 | **Recommendation interface** | §6.5. List sorted by estimated savings. Lifecycle tracking. |

**States, designed for every view:** *loading* (skeletons that match the final layout) · *empty* (what's missing plus the single action that fixes it, e.g. "Connect Anthropic") · *error* (plain-language message, trace ID, retry) · *disconnected / stale* (amber banner with freshness and a link to the fix) · *partial data* (attribution coverage notice).

## 8. Accessibility
WCAG 2.2 AA contrast for all text (lime is never used as text on paper; `lime-700` is used instead). Visible 2px lime focus ring with a 2px offset. Every chart has a "View as table" option and an `aria` summary sentence. Series identity never relies on color alone (legend plus direct labels). Hit targets ≥ 24px (app) and 44px (touch). Tested with keyboard only and with VoiceOver/NVDA in Phase 12.
