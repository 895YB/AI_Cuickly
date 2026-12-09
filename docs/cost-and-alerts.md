# Cost, budgets and alerts

The **Cost** workspace (`/app/cost`) answers: what did AI cost, why did it change, and where is it heading? All amounts
are USD. Decisions are recorded in `docs/adr/0007-cost-budgets-alerts.md`.

## Explorer

- **Totals:** spend in the selected range with the change from the previous period of the same length, the month-end
  forecast (estimated, with its range and typical error), subscriptions, and usage not matched to a project.
- **Chart:** daily, weekly or monthly spend grouped by provider, model, department, team, project, API key, token
  type, usage or subscription, or tool. The six largest groups are shown; the rest fold into *Other*.
- **Breakdown:** spend, change and share per group, with the token split (input, output, cached, seats and other)
  taken from the providers' cost line items.
- **Why spend changed:** a waterfall from the previous period to this one. Volume, mix, price, new models, stopped
  items, seat count and seat price always add up exactly to the change.
- **Export CSV:** one row per day and group, with the token split, in the providers' exact amounts. Every export is
  recorded in the audit log.

## Budgets

A budget covers the whole organization, a department, team, project, provider or model, monthly or quarterly, in USD.
It alerts when spend crosses each threshold (default 50%, 80% and 100%), and optionally when the period's forecast runs
over the budget. Owners, admins and finance members manage budgets. Since Phase 9, budgets live in
**Control → Budgets** (`/app/control`); old *Cost → Budgets* links redirect there.

## Subscriptions

Record seat-based AI subscriptions so they count next to API spend: price per seat, number of seats, monthly or annual
billing, start and optional end and renewal dates, and an owner. A seat or price change applies from its date; earlier
periods keep the old terms. Costs are spread evenly over each billing period's days.

CSV import (`Import CSV`): required columns `name, vendor, unit_price_usd, quantity, start_date`. Optional columns
`plan, billing_period (monthly|annual), end_date, renewal_date, department, team, project, notes`. Dates look like
`2026-12-31`; amounts are USD (other currency symbols are rejected). A row whose name matches an existing subscription
records a seat or price change from its start date. *Check file* previews; nothing is saved unless every row is valid.

## Anomalies

Each provider, model and project is compared with its own previous 28 days, adjusted for the day of the week when its
usage follows a weekly pattern. A day is flagged when its robust score is 3.5 or more *and* it differs from the usual
amount by at least $50 and 10%. These thresholds can be changed per organization. Acknowledge or dismiss each one
(audited); dismissed days no longer alert.

## Alerts and email

After each sync, Cairn checks budgets and the last three complete days for anomalies (and, since Phase 9, spend on
apps marked Not approved and failing integrations). Each event fires once. It appears under the bell in the header
and is emailed, recipients in Bcc, to the roles chosen in **Control → Alert rules** (by default owners, admins and
finance). The demo workspace never alerts or sends email. See `docs/control.md`.

Email settings (`.env`): `SMTP_HOST`, `SMTP_PORT`, `SMTP_STARTTLS`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`. With no
host, email is off and alerts show `not_configured`. In development, Docker Compose runs **Mailpit**: set
`SMTP_HOST=mailpit`, `SMTP_PORT=1025`, `SMTP_STARTTLS=false` and read messages at http://localhost:8025.

## Forecast accuracy

`docker compose exec api python -m app.spend.backtest_report` replays the month-end forecast at days 5, 10, 15, 20 and
25 of the last eight complete months on the demo data and on synthetic series, and reports its error and how often
the actual landed inside the range. The latest run is in `docs/phase-7/forecast-backtest.md`.
