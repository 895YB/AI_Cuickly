# Connecting OpenAI and Anthropic

Cairn reads usage and cost through each provider's **admin API**. It never sends prompts and never changes anything in the
provider account. Admin keys can do more than Cairn uses, so create a dedicated key for Cairn and revoke it if you disconnect.

Enter keys only on the **Integrations** page (owner or admin). They are checked with the provider, encrypted, and never shown
again; Cairn keeps only the last four characters for display.

## OpenAI
1. Sign in at platform.openai.com as an organization owner.
2. Settings → Organization → **Admin keys** → create a key (starts with `sk-admin-`). A project key (`sk-proj-…`) cannot read usage.
3. In Cairn: Integrations → Connect a provider → OpenAI, paste the key, choose how much history to import.

Cairn reads: organization costs (by project, line item and API key), completions usage (by project, API key and model),
projects and project API key names. Today's partial day is included and refreshed on each sync.
Some organizations cannot break costs down by API key; Cairn then reads them per project only. Totals still reconcile,
but API-key mappings on the Attribution list cannot move OpenAI spend (map the project instead).

## Anthropic
1. Sign in to the Claude Console as an organization admin.
2. Settings → **Admin keys** → create a key (starts with `sk-ant-admin`). A regular API key (`sk-ant-api…`) cannot read usage.
3. In Cairn: Integrations → Connect a provider → Anthropic.

Cairn reads: cost (by workspace, API key, model, cost type and token type), usage (by workspace, API key and model),
workspaces and API key names. Anthropic's cost data starts on **January 1, 2026** and reaches back at most 364 days. Daily data
ends at the last UTC midnight, so today's spend appears tomorrow.

## Checking the numbers (the Phase 5 gate)
Each sync compares the provider's own total for the sync window with the sum of Cairn's daily facts. The Integrations page shows
both and their difference; the target is **within ±0.5%**. To check by hand:

1. Pick a range of complete UTC days, for example the last full calendar month.
2. Provider side: OpenAI → Usage page, costs for that range; Anthropic → Console → Cost, same range (both in USD, UTC).
3. Cairn side: Overview with the same custom range; the headline figure for one provider is in the daily chart's table view.
4. Differences usually come from time zones (providers' dashboards may use local time) or from the last 1–2 days, which
   providers restate; Cairn re-reads the last 3 days on every sync.

Amounts not reported in USD are never converted; they are left out and counted on the Integrations page.

## Sync schedule
Every integration syncs about hourly (`SYNC_INTERVAL_MINUTES`, default 60), plus **Sync now** (up to 6 an hour). An integration
is **stale** when its last successful sync is more than 6 hours old and **failing** when its latest attempt failed; both appear
as Overview alerts.
