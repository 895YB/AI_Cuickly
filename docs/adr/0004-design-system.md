# ADR 0004: Design system, chart kit, demo data and the homepage

**Date:** 2026-12-09 · **Status:** Proposed (Phase 4, awaiting approval)

## Tokens and themes
- Tailwind 4 `@theme inline` **semantic tokens** (`page`, `surface`, `raised`, `line`, `fg`, `muted`, `accent`, status and
  `series-1…6`), backed by CSS variables per theme. Components use only semantic tokens, never raw palette values.
- Two themes: **dark** (default, the product) and **paper** (light, for reading and print). Dark mode is a selected palette, not an
  automatic inversion. Paper status colors are darkened to keep text contrast ≥ 4.5:1.
- Type: Geist (UI), Geist Mono (identifiers, tables), Instrument Serif (marketing display only). Self-hosted via Fontsource.

## Charts
- The categorical palette is assigned **in fixed order per entity** (provider → color), never by rank, and was checked with the
  dataviz validator: worst adjacent colour-blind ΔE 10.1 on paper and 11.4 on dark; all checks pass.
- Every chart has a **table view** and a screen-reader summary; tooltips appear on hover *and* keyboard focus and never hold
  information the table lacks. Legends for ≥ 2 series; text is never drawn in a series color.
- **Deviation from the Phase 1 design spec:** daily spend uses **stacked columns**, not a stacked area. With daily data and 3–6
  providers, columns read exactly per day and keep the 2px gap between segments; areas imply interpolation between days.
- No hatching by default (texture is reserved for colour-blind/print modes in a later phase).
- The **hero figure is sans** (Geist), not serif: numbers must align with the rest of the UI and use tabular figures where compared.

## Evidence grammar
Measured values carry no chip. Estimates carry `EST` with the method in a tooltip. Anything from the demo generator carries `DEMO`,
and a demo workspace shows a striped banner. A real organization with no integrations shows an empty state, **never invented figures**.

## Money on the wire
The API sends money as **decimal strings** with one top-level `currency: "USD"` per response (not an object per amount). The
frontend does arithmetic in **BigInt cents** with half-to-even rounding, so sums match the server to the cent.

## Spend-change explanation
`explain()` splits a change into volume, mix, price and new-model effects. Price is computed as the remainder, so the four effects
**always** add up to the change exactly; tested on 500 random cases.

## Homepage
- Built with the app's own components and pre-rendered at build time (`renderToString` + hydration). Only `/` is pre-rendered;
  every other route gets `app.html`. The QueryClient is created in a lazy route wrapper so the homepage bundle carries no data layer.
- **Deviation:** the chapter art swaps panels rather than morphing the hero graph (simpler, works with reduced motion).
- No notifications bell and no Docs link yet: there is nothing behind them.
- Integrations are all labelled **Planned**. No customers, logos, certifications, statistics or testimonials are shown.

## Budgets: results
| Gate | Target | Result |
|---|---|---|
| Lighthouse (mobile) perf / a11y / best practices / SEO | ≥ 95 | 98 / 100 / 100 / 100 |
| Lighthouse (desktop) | ≥ 95 | 100 / 100 / 100 / 100 |
| Mobile LCP | < 2.0 s | **2.2 s (missed)** |
| CLS | < 0.1 | 0 |
| Homepage JS (gzip) | ≤ 90 KB | **105.8 KB (missed)**; react-dom alone is ~62 KB |

The two misses are accepted for now. Options for later: pre-render without hydrating the static sections (islands), or a lighter
runtime for marketing pages.
