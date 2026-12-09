# ROI guide

**ROI** (`/app/roi`) answers "What does each AI dollar return?" in two clearly separate parts.

## Measured unit costs
- **Cost per 1M tokens**, for all API usage and by model, provider, project, team, department or token
  type. Only token-priced cost counts (input, output and cache tokens).
- **Per seat-based tool** (GitHub Copilot today): seats, active users, active user-days, cost, cost per
  seat and cost per active user. Cost comes from the subscriptions you link to the tool on
  *Cost → Subscriptions* (choose the integration). Without one, the cost shows "—".

## Estimated value (marked EST)
`Estimated value = active user-days × minutes saved per active day ÷ 60 × loaded hourly cost`

- **Active user-days** are measured. **Minutes saved** and **loaded hourly cost** are your assumptions.
- **Break-even minutes**: how many minutes a tool must save per active day to pay for itself at your
  hourly cost. If people plausibly save more than that, the tool pays for itself.
- Cairn never supplies default assumptions for your organization. The demo workspace uses example
  inputs, labelled as such.

## Assumptions
Owners, admins and finance can save assumptions (minutes 0–480, hourly cost in USD) with an optional note
on where they come from. Each save is a new version; earlier versions stay listed and are never
rewritten. Every change is in the audit log. Everyone else can see the current values.

All amounts are USD only.
