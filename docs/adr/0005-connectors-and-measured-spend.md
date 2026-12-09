# ADR 0005: Connectors, the credential vault and measured spend

**Date:** 2026-12-09 · **Status:** Proposed (Phase 5, awaiting approval)

## Scope
Read-only connectors for the **OpenAI** and **Anthropic** admin APIs; an encrypted credential vault; scheduled and manual
syncs; raw → normalized daily facts; reconciliation against provider totals; attribution rules v1; external entities; the
AI inventory (Visibility), the Asset Graph v1 and Integration Health. The Overview now shows measured spend.

## Credential vault
- Envelope encryption with AES-256-GCM. `CREDENTIALS_MASTER_KEY` (32 random bytes, base64, from the environment / a secret
  manager) wraps one **data key per organization** (`org_data_keys`). Each credential is encrypted with its org's data key.
- Additional authenticated data binds every ciphertext to its place: `cairn:dek:{org}` for wrapped keys and
  `cairn:credential:{org}:{integration}` for credentials. A ciphertext copied to another org or integration fails to decrypt.
- Only the **last four characters** are stored in clear text, for display. Keys never appear in API responses, logs, audit
  entries or sync errors (errors pass through `redact()` with the secret before they are stored).
- Without the master key, connecting returns 503 and syncs fail with a clear error. The key is required at startup in staging
  and production. Rotating the master key (re-wrapping data keys) is a later, operational task; `key_version` is stored for it.

## Pipeline
1. **Validate** the key against a cheap admin read before storing it (401 → "not an Admin key", 403 → missing permission).
2. **Discover** projects/workspaces and API keys (`external_entities`). Entities seen in usage but not listed by the provider
   (for example deleted keys) are kept with `discovered = false` and labelled "Not listed".
3. **Fetch** daily cost and usage buckets for the sync window and **replace** the raw rows for that window
   (`raw_usage_records`, idempotent by a hash of kind, day and grouping key).
4. **Rebuild facts** (`usage_facts_daily`) for the window from raw rows: canonical model names (snapshot dates stripped),
   entity links, attribution, exact `Numeric(20,8)` USD. Re-syncing never double-counts.
5. **Reconcile**: the provider's *ungrouped* cost total for the same window is compared with Σ Cairn cost facts. Tolerance
   **±0.5%**; the result is shown per integration.
6. Window: first sync imports the chosen history (default 90 days); later syncs re-read the last **3 days** to pick up
   provider restatements.

## Money and currency
USD only. Provider amounts are parsed as decimals (OpenAI JSON is parsed with `parse_float=str`; Anthropic cents are
divided by 100 exactly). **Rows in any other currency are held out of every total, never converted**, counted per run, and
surfaced as an alert.

## Provider specifics
- **OpenAI:** `GET /v1/organization/costs` grouped by `project_id, line_item, api_key_id`; `GET /v1/organization/usage/completions`
  grouped by `project_id, api_key_id, model`; projects and project API keys for discovery. Daily data includes today's partial day.
- **Anthropic:** the official `anthropic` SDK (2.18) analytics endpoints (beta `analytics-usage-cost-2026-08-24`), cost grouped
  by `workspace_id, api_key_id, model, cost_type, token_type`, usage grouped by `workspace_id, api_key_id, model`. Data starts
  2026-01-01, reaches back at most 364 days, ≤ 31 days per request. Daily buckets end at the last UTC midnight, so **today is
  read tomorrow**; "Data through" says so. `data_refreshed_at` is shown as "Provider refreshed …".
- Retries: 5 attempts with exponential backoff and jitter, honouring `Retry-After` (capped at 60 s). 401/403 are not retried.

## Scheduler and tenancy
- Celery beat runs `cairn.sync_due` every 15 minutes; integrations not synced for `SYNC_INTERVAL_MINUTES` (60) are queued.
  A Redis lock per integration prevents overlapping syncs.
- Listing due integrations across tenants needs no superuser and no `BYPASSRLS`: a `SECURITY DEFINER` function
  `cairn_due_integrations()` returns only `(org_id, id)` pairs. Each sync then runs **inside that org's RLS context**.
- All new tables have RLS enabled and forced, composite `(org_id, id)` foreign keys, and are covered by the isolation suite.

## Attribution v1
Rules map an entity (direct) or a name pattern (`name contains`, case-insensitive) to a Cairn project. Precedence:
API-key rule → scope (project/workspace) rule; direct beats name rules; then priority. Rule changes re-attribute all history at
once. Spend without a match is "Unattributed" — never guessed.

## Explaining change with measured data
The volume/mix/price/new decomposition uses tokens per model. Charges with no tokens (web search, tool calls) count as one unit,
so their changes read as price effects rather than as new models.

## Deviations and deferrals
- **Price catalog deferred.** Both providers report measured dollars, so Phase 5 needs no list prices. A catalog is needed for
  *estimates* (seat tools, cheaper-model candidates) and will arrive with Optimization (Phase 10), sourced and dated.
- Facts are one row per day × provider dimensions with token columns, rather than one row per token type: fewer rows, same totals.
- Model aliases are normalised in code (snapshot dates stripped), not a mapping table yet.
- OpenAI usage covers the completions endpoint; embeddings, images, audio and moderation usage endpoints are not read yet. Their
  **cost** is included (costs are complete); only token/request counts for those are missing from Visibility.
- Some OpenAI organizations cannot group costs by API key (OpenAI answers 400, "group_by=api_key_id is unavailable for this
  organization"). Cairn then reads costs without the key split: totals and reconciliation are unaffected, but OpenAI spend
  cannot be attributed per API key there, only per project.
- The ±0.5% gate is proven against provider-shaped fakes in tests. **It must still be confirmed against real accounts.**
