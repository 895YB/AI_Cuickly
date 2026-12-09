# ADR 0007 — Cost workspace, forecasts, anomalies, budgets and alerts

**Status:** accepted for Phase 7 · **Date:** 2026-12-09

## Context

Phase 7 adds the Cost workspace: a cost explorer with breakdowns and the token split, an explanation of why spend
changed, a month-end forecast, anomaly detection, budgets, alerts (in-app and email), CSV export, and subscriptions
entered by hand or from a CSV. Its gate: the explanation's effects sum exactly to the change (property-tested), and a
forecast backtest is reported.

## Decisions

1. **One ledger for every cost view.** `app/spend/ledger.py` turns an organization's data into dated cost lines
   (`source` usage or subscription; provider, model, token type, project, team, department, API key, tool). Real
   organizations read `usage_facts_daily` plus their subscriptions. The demo workspace reads the deterministic generator
   plus any subscriptions a visitor adds. The Cost pages *and the Overview* compute from it, so a figure never differs
   between pages (a test asserts the Overview total equals the Cost summary).
2. **Computed on request, not stored.** Breakdowns, explanations, forecasts and anomalies are recomputed from the ledger
   with fixed, published parameters (returned in each response), so any figure can be reproduced. Only human decisions
   (budgets, anomaly reviews, thresholds, subscriptions) and alert events are stored. Six tables, all with forced
   row-level security: `budgets`, `alert_events`, `anomaly_reviews`, `spend_settings`, `subscriptions`,
   `subscription_terms`.
3. **Explanation buckets sum exactly.** Volume, mix, price, new, discontinued (usage), and seat count and seat price
   (subscriptions) are computed exactly, rounded to cents, and any rounding remainder goes to price and is reported.
   Hypothesis checks the exact sum on 3,000 random cases, plus zero effects for no change and pure volume for scaling.
4. **Forecast: run rate, corrected by its own track record.** Month to date + a 14-day EWMA run rate with
   day-of-week factors for the remaining days, multiplied by (1 + median of the method's own past errors at that
   horizon), plus known subscription charges exactly. The band is the 10th–90th percentile of those errors (at least 10
   backtest origins). With less history the band falls back to recent variation and says so (`band`: backtest,
   fallback, none). The backtest report (`python -m app.spend.backtest_report`,
   `docs/phase-7/forecast-backtest.md`) runs on demo and synthetic series only, labelled as such.
   The median correction cut month-end error on the demo data from about 3.7% to 1.3%.
5. **Anomalies: robust z on a weekday-adjusted baseline.** For each provider, model and project: the median and MAD of
   the previous 28 days, after dividing by robust (median-based) weekday factors when the series has a clear weekly
   pattern. Flag when |z| ≥ 3.5 and the difference is at least max($50, 10%). Thresholds are per organization. Without
   the weekday adjustment, the demo flagged ordinary weekends as drops. A value needs 28 days of its own history.
6. **Subscriptions are effective-dated and amortized.** A subscription has terms (unit price × quantity from a date);
   each billing period's cost is spread evenly over its days. Prices are what the customer enters, in USD. Cairn never
   assumes a vendor price. The demo's subscriptions have generic names and invented prices, and are read-only.
7. **Alerts after each sync, once per event.** After a successful sync of a real organization, budgets (thresholds and
   forecast over budget) and anomalies on the last 3 complete days are checked. Each event has a dedup key and a unique
   constraint, so it fires once. New events are emailed (Bcc) to owners, admins and finance members. Demo organizations
   are never evaluated and never email. Without SMTP settings, email status is `not_configured`; alerts still appear
   in-app. Alert evaluation failures are logged and never fail the sync.
8. **Permissions.** Every member who can read the organization can read cost data. Budgets, subscriptions, thresholds,
   anomaly reviews and acknowledging alerts need the new `spend:write` (owner, admin, finance). Every write and every
   CSV export is audited.
9. **CSV export keeps exact amounts.** Display rounds to cents per cell; the export carries the provider's amounts
   unrounded, so it sums to the same total as the app.

## Deferred

- Scoping team leads to their own teams (Phase 9, Control). They keep organization-wide read for now.
- A general alert-rules engine and alert channels other than email (Phase 9).
- Grouping consecutive anomaly days into one event. A sustained step is flagged daily until it enters the 28-day
  baseline (about two weeks).
- Linking a subscription's seat count to a seat integration automatically. The synced seat count is shown beside the
  entered quantity.
