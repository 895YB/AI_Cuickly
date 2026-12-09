# ADR 0010: Optimization recommends from fixed rules, shows its arithmetic, and records decisions only

**Status:** Proposed (Phase 10, awaiting approval) · **Date:** 2026-12-09

## Context
Phase 10 (Optimization) answers "Where can we spend less for the same result?" with the MVP rules from
`docs/phase-1/04-architecture.md` §7.4, the recommendation lifecycle from the requirements (§F) and the model
comparison lab from the design direction. The roadmap left the Phase 10 gate blank; this ADR proposes one.

## Decisions
1. **Rules, not a model.** Five rule keys, all pure functions over the data:
   - *Unused seats*: an active seat with no activity for N days (default 30), or never used and assigned more than
     N days ago. Saving = unused seats × the seat price of the subscription linked to the tool.
   - *Duplicate tools*: the same login holding seats in two seat tools of one category (saving at the cheaper
     seat), and two or more approved or under-review apps of one category with spend. For the second, the number
     of people using both is unknown, so **no saving is estimated** (low confidence).
   - *Idle API keys*: active keys with no usage for N days. **Security hygiene, not a saving.** Skipped where
     usage is not reported per key (some OpenAI organizations), and for keys first seen less than N days ago.
   - *Cheaper model candidates*: a project's tokens on model A repriced at model B of the same provider (and the
     same family, when the catalog gives one), per token type. Shown only above a minimum monthly spend and
     saving. Always "evaluate quality first"; Cairn never switches models.
   - *Budget risk*: the forecast or actual spend for the period is over the budget.
2. **Every recommendation shows its formula and each input with its value and source** (a sync time, an entered
   subscription, a catalog price with its URL and date, or a measured figure). Estimates carry the EST chip.
3. **Confidence.** High: every input is measured or entered. Medium: model candidates priced from the catalog
   for both models, or seat findings with no price. Low: prices from measured cost only, or overlaps of unknown
   size. **The headline "open savings" counts only high and medium**; low-confidence candidates are totalled
   separately, so the page never leads with its least certain number.
4. **No bundled prices** (the user's choice). The customer enters list prices per model, USD per 1M tokens, with
   an https source page and the date checked; prices older than 90 days are flagged. Without a catalog price,
   candidates fall back to the customer's own measured cost per token type (at least 100,000 tokens of a type).
5. **Lifecycle:** open → accepted → realized, or dismissed (a reason is required), and reopen. Actions need
   `spend:write` (owner, admin, finance), are audited (`recommendation.accepted`, `.dismissed`, `.realized`,
   `.reopened`) and **record decisions only**.
6. **Realized savings are measured, not copied from the estimate.** For unused seats, from the linked
   subscriptions' monthly cost; for model candidates, from the project's monthly cost with the provider across all
   models (volume changes count too, and the UI says so). Other rules cannot be measured from Cairn's data and say
   so.
7. **Recomputed on read**, stored in `recommendations` (one row per organization, rule and entity) so decisions
   survive refreshes. A finding that disappears is marked "no longer applies"; its decision is kept.
8. **Visibility.** Team leads see only recommendations tied to their teams (model candidates and budget risk);
   seat and key findings are organization-wide. Evidence naming people is hidden from roles without
   `members:read`.
9. **Model comparison lab:** measured tokens, cost and cost per 1M by token type next to the catalog price and
   "the same tokens at list price". Latency and quality are "Not measured"; nothing is invented.
10. **Proposed gate:** every recommendation shows its formula and each input with its source; actions only record
    decisions and are audited; realized savings are measured from the data afterwards (tests:
    `backend/tests/test_optimize.py`).

## Deferred
A conversational copilot over the ledger (post-MVP); evaluations and latency from OpenTelemetry; recommendations
in alert emails; automatic discovery of duplicate tools from expenses or SSO; any automatic change (never without
explicit per-action authorization).
