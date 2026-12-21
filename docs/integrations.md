# Connecting providers

OpenAI and Anthropic are read for spend; GitHub Copilot is read for seats and adoption.

Every connector is **Beta** for now. OpenAI and Anthropic were connected to real accounts and
reconciled, but those accounts had $0 spend; each becomes *Available* once a month of non-zero
spend reconciles within ±0.5% ([validation](integrations/validation.md)).

Phase 11 connectors each have their own page. They are **Beta**: built from the provider's current documentation and
tested against fakes that follow it, but not yet against a real account. Each page lists what to confirm on the first
live test.

| Provider | Reads | Status |
|---|---|---|
| [Cursor (Grok Build)](integrations/cursor.md) | Seats, daily per-person activity, on-demand charges | Beta |
| [Azure OpenAI](integrations/azure-openai.md) | Daily cost by resource group (Cost Management) | Beta |
| [AWS Bedrock](integrations/aws-bedrock.md) | Daily cost by usage type (Cost Explorer, via a role) | Beta |
| [Google Vertex AI](integrations/google-vertex.md) | Daily cost by SKU (Cloud Billing export in BigQuery) | Beta |
| [Google Workspace](integrations/google-workspace.md) | People, departments, suspended status | Beta |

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

## GitHub Copilot

Cairn reads Copilot **seat assignments** and GitHub's **daily per-user usage report** for one GitHub organization on
Copilot Business or Enterprise. It never reads code, prompts or suggestions and never changes seats.

1. In the organization's settings, under Copilot → Policies, enable **Copilot usage metrics**. Without it GitHub
   publishes no daily reports, and Cairn's sync fails with a message that says so (instead of showing zero use).
2. An **organization owner** creates a classic personal access token with the **`read:org`** scope (GitHub → Settings →
   Developer settings → Personal access tokens). `manage_billing:copilot` also works. A classic token is the documented path; a
   fine-grained token can work if it can read Copilot seats and has *View Organization Copilot Metrics*, and the
   connect check names whatever is missing. Create it only
   for Cairn, with an expiry you track, and revoke it when you disconnect.
3. On **Integrations**, choose *GitHub Copilot*, enter the organization login (the `your-org` in `github.com/your-org`)
   and the token. Cairn checks both with GitHub before saving.

What Cairn calls (API version `2026-03-10`):

| Call | Used for |
|---|---|
| `GET /orgs/{org}/copilot/billing` | Validating access |
| `GET /orgs/{org}/copilot/billing/seats` | Seats: assignee, plan, assigned date, last activity and editor, pending cancellation |
| `GET /orgs/{org}/copilot/metrics/reports/users-1-day?day=` | One report per day; its files are downloaded from GitHub's signed links |

The report links are signed storage URLs. Cairn downloads them **without** the GitHub token (the token is only ever sent
to the GitHub API host) and only over HTTPS.

Limits that come from GitHub, not Cairn:

- Daily reports exist from **October 10, 2025** and go back about one year; older history cannot be imported.
- A day's report appears the next day, so *today* never has data.
- Copilot is billed per seat, and the API does not report seat prices. Cairn therefore shows Copilot under **Adoption**,
  not as spend; it does not invent a price.

### How Adoption counts

- **Active user (day):** started an interaction, received generated code, or used chat, agent mode or the CLI that day.
  A user who appears in the report with only telemetry is not active.
- **Seat used (range):** active in the range, or GitHub's own "last activity" falls in the range.
- **Idle seat:** no use for **30+ days as of today**, or never used and assigned more than 30 days ago. Newer unused
  seats are counted separately as *new, not used yet*.
- **Department:** a GitHub login belongs to a person only when the person's **external ID equals the login**
  (case-insensitive) or an admin links them on the Adoption page. Cairn never guesses from names or emails; unmatched
  seats are shown as *Not in the directory*.
- Viewers see totals and departments only; the per-person idle-seat list and login matching need a role that can see
  members.

### Checking adoption (the Phase 6 gate)

Pick a range of complete days and compare with GitHub (organization → Insights → Copilot usage, or the same reports):
the number of seats on the Integrations page should equal the seat count in GitHub's billing page, and the idle-seat
list should match seats whose *Last activity* in GitHub's seat list is older than 30 days.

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
