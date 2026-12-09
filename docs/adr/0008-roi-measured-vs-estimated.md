# ADR 0008: ROI keeps measured and estimated figures apart

**Status:** Proposed (Phase 8, awaiting approval) · **Date:** 2026-12-09

## Context
Phase 1 decided that ROI is "thin and honest" (FR-8): measured unit costs, plus an estimate built only
from assumptions the customer enters. The Phase 8 gate is "Measured vs estimated are separated everywhere."

## Decisions
1. **Two endpoints, two evidence labels.** `GET /roi/unit-metrics` returns only measured (or demo) figures
   and contains no assumption. `GET /roi/estimate` is always `evidence: "estimated"` and returns its
   formula. No response mixes the two, and a test checks that unit metrics contain no estimate fields.
2. **Every estimate input names its source:** `measured` (active user-days from the tool's usage
   reports), `assumed` (minutes saved per active day, loaded hourly cost) or `entered` (subscription prices).
3. **No default assumptions for a real organization.** Until someone enters them, there is no estimate.
   The demo workspace uses example inputs (15 minutes, $70.00 an hour), labelled "not a benchmark".
4. **Break-even minutes** (cost ÷ (active user-days × hourly cost ÷ 60)) are shown next to the estimate.
   They need only the hourly cost, so they are less sensitive to the hardest assumption to know.
5. **Assumptions are versioned and append-only.** Each save adds a version; the app role has only
   SELECT and INSERT on `roi_assumptions`, so history cannot be rewritten. Saves are audited
   (`roi.assumptions_changed`) and need `spend:write` (owner, admin, finance).
6. **Cost per 1M tokens uses token-priced cost only** (input, output, cache read/write). Other line
   items (for example web search or storage) are not per token and are left out.
7. **Seat-tool cost comes from subscriptions linked to the tool's integration.** Without a linked
   subscription the cost is unknown and shown as "—", never as $0.
8. **Scope:** the estimate covers seat-based tools with per-person daily activity (GitHub Copilot
   today). API usage has no per-person activity, so it is not part of the estimate.
9. **In the UI** the estimate lives in its own dashed, hatched panel (the evidence grammar for
   "estimated"), and every estimated figure carries the EST chip.

## Deferred
Business unit metrics (cost per ticket, per feature, per customer) need outcome data from other
systems (post-MVP tagging ingest). Estimates per department, and per-tool assumptions, come later.
