# 05 — Database ER Diagram & Data Model

Conventions: UUID primary keys (`uuid7` for time ordering) · `created_at`/`updated_at timestamptz` · every tenant table has
`org_id` + RLS · money = `NUMERIC(20,8)` + `currency CHAR(3) CHECK (currency='USD')` · soft delete only where audit needs it.

## 1. ER diagram — MVP

```mermaid
erDiagram
  ORGANIZATIONS ||--o{ MEMBERSHIPS : has
  USERS ||--o{ MEMBERSHIPS : joins
  ROLES ||--o{ MEMBERSHIPS : grants
  ROLES ||--o{ ROLE_PERMISSIONS : contains
  ORGANIZATIONS ||--o{ INVITATIONS : sends

  ORGANIZATIONS ||--o{ DEPARTMENTS : has
  DEPARTMENTS ||--o{ TEAMS : contains
  TEAMS ||--o{ PEOPLE : "primary team"
  ORGANIZATIONS ||--o{ PROJECTS : has
  TEAMS ||--o{ PROJECTS : owns
  USERS |o--o| PEOPLE : "may be"

  PROVIDERS ||--o{ MODELS : offers
  MODELS ||--o{ MODEL_PRICES : "priced by (effective-dated)"
  MODELS ||--o{ MODEL_ALIASES : "known as"
  PROVIDERS ||--o{ AI_APPLICATIONS : "vendor of"

  ORGANIZATIONS ||--o{ INTEGRATIONS : connects
  PROVIDERS ||--o{ INTEGRATIONS : "via"
  INTEGRATIONS ||--|| CREDENTIALS : "secured by"
  INTEGRATIONS ||--o{ SYNC_RUNS : runs
  INTEGRATIONS ||--o{ EXTERNAL_ENTITIES : discovers
  INTEGRATIONS ||--o{ RAW_USAGE_RECORDS : ingests

  ORGANIZATIONS ||--o{ ATTRIBUTION_RULES : defines
  EXTERNAL_ENTITIES ||--o{ ENTITY_ATTRIBUTIONS : "resolved to"
  ENTITY_ATTRIBUTIONS }o--o| PROJECTS : to
  ENTITY_ATTRIBUTIONS }o--o| TEAMS : to
  ENTITY_ATTRIBUTIONS }o--o| PEOPLE : to

  EXTERNAL_ENTITIES ||--o{ USAGE_FACT_DAILY : generates
  MODELS ||--o{ USAGE_FACT_DAILY : "used in"

  ORGANIZATIONS ||--o{ ORG_AI_APPLICATIONS : registers
  AI_APPLICATIONS ||--o{ ORG_AI_APPLICATIONS : "registered as"
  ORG_AI_APPLICATIONS ||--o{ SUBSCRIPTIONS : "billed via"
  SUBSCRIPTIONS ||--o{ SEATS : includes
  PEOPLE ||--o{ SEATS : holds
  SEATS ||--o{ SEAT_ACTIVITY_DAILY : logs

  ORGANIZATIONS ||--o{ BUDGETS : sets
  BUDGETS ||--o{ ALERT_EVENTS : triggers
  ORGANIZATIONS ||--o{ ALERT_RULES : configures
  ALERT_RULES ||--o{ ALERT_EVENTS : fires
  ORGANIZATIONS ||--o{ ANOMALIES : detects
  ORGANIZATIONS ||--o{ FORECASTS : computes
  ORGANIZATIONS ||--o{ RECOMMENDATIONS : produces
  RECOMMENDATIONS ||--o{ RECOMMENDATION_EVENTS : "lifecycle"
  ORGANIZATIONS ||--o{ ROI_ASSUMPTIONS : enters
  ORGANIZATIONS ||--o{ AUDIT_LOGS : records

  USAGE_FACT_DAILY {
    uuid org_id
    date usage_date
    uuid integration_id
    uuid external_entity_id
    uuid model_id "nullable: unknown model"
    text raw_model_name
    text token_type "input|output|cached_input|cache_write|other"
    bigint quantity
    text unit "tokens|requests|images|seconds"
    numeric cost_amount
    char currency "USD"
    text evidence "measured|estimated"
    uuid project_id "denormalized attribution"
    uuid team_id
    uuid department_id
    uuid person_id
  }
  MODEL_PRICES {
    uuid model_id
    text token_type
    numeric usd_per_million
    date effective_from
    date effective_to
    text source_url
    timestamptz verified_at
  }
  EXTERNAL_ENTITIES {
    uuid id
    uuid org_id
    uuid integration_id
    text kind "api_key|provider_project|workspace|seat_user|member"
    text external_id
    text display_name
    text email "for seat users"
    timestamptz last_seen_at
  }
  BUDGETS {
    uuid id
    uuid org_id
    text scope_type "org|department|team|project|provider|model"
    uuid scope_id
    text period "monthly|quarterly"
    numeric amount
    char currency "USD"
    int[] alert_thresholds_pct
  }
  RECOMMENDATIONS {
    uuid id
    uuid org_id
    text rule_key
    text status "open|accepted|dismissed|realized"
    numeric est_monthly_savings
    char currency "USD"
    text confidence
    jsonb assumptions
    text formula
    jsonb evidence_refs
  }
```

## 2. Table notes

| Table | Purpose / key decisions |
|---|---|
| `organizations` | `plan`, `data_version` (cache bust), `retention_days`, `is_demo` (demo orgs never mix with real data). |
| `users` / `memberships` / `roles` / `role_permissions` / `permissions` | App users. A membership holds the role. A `team_lead` role has a scope list (`membership_team_scopes`). |
| `people` | The **employee directory**, separate from app users. Most employees never log in, but their spend and seats are attributed to them. Matched by email. |
| `departments` / `teams` / `projects` | The attribution targets. Teams belong to departments. Projects optionally belong to a team. |
| `providers` / `models` / `model_aliases` / `model_prices` | **Global catalog** (no `org_id`). Prices are effective-dated, with a source URL and a `verified_at` date. This is how we avoid fabricated pricing. |
| `integrations` / `credentials` | One row per connected account. `credentials.ciphertext`, `wrapped_dek`, `last4`, `key_version`. |
| `sync_runs` | `status`, `window_start/end`, `cursor`, `records_fetched/upserted`, `error_class`, `error_message`, `duration_ms`. Powers Integration Health. |
| `external_entities` | Provider-side objects (API keys, OpenAI projects, Anthropic workspaces, seat users). Attribution starts here. |
| `attribution_rules` / `entity_attributions` | Rules (`match_kind`, `pattern`, `priority`, target) → resolved attribution per entity, with `rule_id` kept for explanation. |
| `raw_usage_records` | Monthly partitions. JSONB `payload`, `source_record_hash` (unique per integration) for idempotent re-syncs. |
| `usage_fact_daily` | Monthly partitions. The **single source of truth** for API spend. Attribution columns are denormalized for fast group-by and re-computed when rules change. |
| `ai_applications` (global) / `org_ai_applications` | Catalog of known AI tools, plus each org's registry status (`approved`, `under_review`, `unapproved`), owner and category. |
| `subscriptions` / `seats` / `seat_activity_daily` | Seat-based spend (Copilot, Cursor, ChatGPT/Claude Teams, CSV). `subscriptions.unit_price`, `billing_period`, `renewal_date`. |
| `budgets` / `alert_rules` / `alert_events` | Thresholds and the notifications they fire. Events are deduplicated per period and threshold. |
| `anomalies` / `forecasts` | Stored outputs, with `method`, `params` and `computed_at` so results can be reproduced. |
| `recommendations` / `recommendation_events` | Lifecycle with actor, reason and realized savings. |
| `roi_assumptions` | Customer-entered inputs (e.g. minutes saved per active user per day, loaded hourly cost in USD), versioned. |
| `audit_logs` | Append-only. `actor_user_id`, `action`, `target_type/id`, `before/after` JSONB (secrets redacted), `ip`, `user_agent`. |
| `demo_requests` | From the marketing site. Not tenant-scoped. Stores only the minimal PII needed, with a retention policy. |

## 3. Post-MVP tables (designed now so the model doesn't need breaking changes later)
`agent_runs`, `agent_spans` (OTel GenAI: trace_id, span_id, parent, kind, model, tokens, latency_ms, status, cost) ·
`policies`, `policy_violations` · `approval_requests` · `oauth_app_grants` (shadow AI signals) · `outcome_metrics` (ROI integrations).

## 4. Indexing & scale notes
- `usage_fact_daily`: PK `(org_id, usage_date, id)`. Indexes `(org_id, usage_date, model_id)`, `(org_id, usage_date, project_id)`, `(org_id, usage_date, team_id)`.
- Materialized monthly rollups (`usage_fact_monthly`) are refreshed after each sync, for executive views.
- Expected size at the beachhead: ~10k–200k fact rows per org per month. Postgres handles this easily. The design allows moving to TimescaleDB or ClickHouse if a customer exceeds about 50M rows/month.
