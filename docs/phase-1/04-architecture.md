# 04 — System Architecture

---

## 1. Stack decisions

| Layer | Choice | Reasoning / change from the brief |
|---|---|---|
| Frontend | React 18 + TypeScript + Vite + Tailwind CSS + React Router | As specified. |
| Server state | **TanStack Query** | Caching, retries and stale-while-revalidate for dashboards. Avoids a hand-rolled fetch layer. |
| Validation (FE) | **Zod**, with types generated from OpenAPI (`openapi-typescript`) | Keeps the frontend and backend contracts in sync. |
| Charts | **Recharts** for standard charts, plus **custom SVG** for the anomaly band, waterfall (change explanation) and trace viewer | Recharts cannot do the explanation waterfall or the evidence styling (hatched estimates) cleanly. |
| Graph | **Cytoscape.js** (canvas, built-in layouts, compound nodes, handles thousands of nodes) | React Flow is better for editable diagrams, not for exploring a dense network. Sigma.js scales further, but its interaction model is weaker. Cytoscape is the right middle. |
| Marketing site | **Same Vite app, separate route bundle, pre-rendered** (`vite-plugin-ssg` or similar) for SEO | One brand system. The hero graph is lazy-loaded so it never blocks LCP. *Alternative:* Astro for the marketing site. Revisit if SEO needs grow. |
| Backend | Python 3.12 + FastAPI + SQLAlchemy 2.0 (async) + Pydantic v2 + **Alembic** | As specified, plus migrations. |
| DB | PostgreSQL 16, with **row-level security** and monthly partitioning of fact tables | TimescaleDB is optional later if fact volume demands it. |
| Jobs | Celery + Redis (broker) + Celery Beat (sync schedules) | Syncs, backfills, aggregation, anomaly scans, forecasts, email. |
| Cache | Redis | Dashboard query cache keyed by `org_id + query hash + data_version`. |
| Auth | **Decision needed (§6).** | |
| Secrets | Envelope encryption: a per-org data key encrypts provider credentials. The master key is in a KMS (prod) or env (dev only). | Provider admin keys are highly sensitive. |
| Email | Transactional provider (Postmark / SES) | Alerts, invites. |
| Observability | OpenTelemetry → Grafana stack or a managed APM. Structured JSON logs. Sentry for errors. | |
| Infra | Docker. Cloud choice decided in Phase 13 (recommended: AWS ECS Fargate + RDS + ElastiCache, or a PaaS like Render/Fly for pilots). | |

---

## 2. High-level architecture

```mermaid
flowchart LR
  subgraph Sources["External sources (read-only)"]
    OAI[OpenAI Admin<br/>Usage + Costs API]
    ANT[Anthropic Admin<br/>Usage + Cost API]
    GH[GitHub Copilot<br/>Seats + Metrics]
    CUR[Cursor Admin API]
    CSV[CSV / invoice upload<br/>org chart, subscriptions]
    OTEL[OTLP GenAI spans<br/>post-MVP]
  end

  subgraph Workers["Ingestion workers (Celery)"]
    CONN[Connector plugins]
    RAW[(raw_usage_records)]
    NORM[Normalizer<br/>model canonicalization<br/>price catalog]
    ATTR[Attribution engine]
    AGG[Aggregator]
    INTEL[Intelligence jobs<br/>forecast · anomalies ·<br/>explanations · recommendations]
  end

  subgraph Core["Core platform"]
    API[FastAPI REST /api/v1]
    PG[(PostgreSQL<br/>RLS by org_id)]
    REDIS[(Redis<br/>cache + broker)]
  end

  subgraph Web["Frontend"]
    MKT[Marketing site<br/>pre-rendered]
    APP[Command Center SPA]
  end

  Sources --> CONN --> RAW --> NORM --> ATTR --> AGG --> PG
  AGG --> INTEL --> PG
  APP <--> API <--> PG
  API <--> REDIS
  Workers <--> REDIS
  MKT -->|demo request| API
```

### Backend module layout (modular monolith)

Start as a modular monolith. Microservices would slow a 1–3 person team and buy nothing at this scale.

```
backend/app/
  core/          config, security, db session, RLS context, money, logging
  tenancy/       orgs, users, memberships, roles, invitations
  directory/     departments, teams, people, projects
  catalog/       providers, models, model_prices (global, read-only to tenants)
  integrations/  connection CRUD, credential vault, connector registry, sync runs
    connectors/  openai.py, anthropic.py, github_copilot.py, cursor.py, csv_import.py
  ingestion/     raw storage, normalizer, attribution engine, aggregation
  spend/         cost queries, explanations, forecasts, anomalies
  adoption/      active users, adoption rates
  roi/           unit metrics, estimate models
  control/       budgets, alert rules, app registry, policies, audit log
  optimization/  rules engine, recommendations
  graph/         asset graph projection
  search/        command-palette search
```

Each module has `models.py`, `schemas.py`, `service.py`, `router.py` and `tests/`. Modules talk to each other through service functions, not through each other's tables.

---

## 3. Multi-tenancy & isolation

- Every tenant table has `org_id UUID NOT NULL`, indexed first in composite indexes.
- **Defense in depth:**
  1. Application layer: every query goes through a repository that requires `org_id` from the authenticated context.
  2. **Postgres RLS:** `SET LOCAL app.current_org = '<uuid>'` per transaction, with policies `USING (org_id = current_setting('app.current_org')::uuid)`. The app DB role is not a table owner and does not have `BYPASSRLS`.
  3. Tests: an automated tenant-isolation suite tries cross-org reads and writes on every endpoint (Phase 12, started in Phase 3).
- Global catalog tables (`providers`, `models`, `model_prices`) have no `org_id` and are read-only to the app role.
- Celery jobs carry `org_id` explicitly and set the RLS context before touching data.

---

## 4. Money & currency handling (USD mandate)

| Rule | Implementation |
|---|---|
| Storage | `NUMERIC(20,8)` for amounts, with a `currency CHAR(3) NOT NULL DEFAULT 'USD' CHECK (currency = 'USD')`. 8 decimals because per-token costs are tiny. |
| Unit prices | `NUMERIC(20,10)` USD per 1M tokens (or per unit). Effective-dated. |
| Python | `decimal.Decimal` only. A shared `Money` value type with `amount: Decimal` and `currency: Literal["USD"]`. Float arithmetic on money fails a lint rule (custom ruff/semgrep check). |
| API | Money serialized as `{"amount": "1234.56789000", "currency": "USD"}`. Amounts are **strings**, so JSON never turns them into floats. |
| Frontend | Parsed with a decimal library (`decimal.js-light`). Displayed with `Intl.NumberFormat('en-US', {style:'currency', currency:'USD'})`. Compact form `$61.4k` on charts. No locale-based currency switching. |
| Rounding | Full precision in storage and aggregation. Rounded **only at display** (2 decimals, or 4 for unit prices) using ROUND_HALF_EVEN. |
| Non-USD source data | If a provider ever reports a non-USD amount, the record is **flagged and held out of totals** with a visible warning. **No automatic conversion** (per the brief). |
| INR | Never rendered. A CI test greps the built frontend for `₹` and `INR`. |

---

## 5. Ingestion pipeline

1. **Connector** (per provider) implements:
   ```python
   class Connector(Protocol):
       kind: str
       def validate_credentials(self) -> ValidationResult
       def discover(self) -> list[ExternalEntity]          # keys, projects, workspaces, seats
       def fetch_usage(self, start, end) -> Iterator[RawRecord]
       def fetch_costs(self, start, end) -> Iterator[RawRecord]
       rate_limit: RateLimitPolicy
       freshness_sla: timedelta
   ```
2. **Raw records** are stored as-is (JSONB plus a hash for idempotency) in `raw_usage_records`, partitioned monthly. Re-syncing a window is idempotent: upsert by `(integration_id, source_record_hash)`.
3. **Normalizer** maps provider model IDs to canonical `models` through `model_aliases`. It computes cost:
   - if the provider reports cost, use it → `evidence = measured`;
   - otherwise tokens × catalog price at that date → `evidence = estimated`.
4. **Attribution engine** applies `attribution_rules` in priority order to the `external_entity` → (project, team, department, person). Anything that does not match goes to **Unattributed**.
5. **Aggregator** writes `usage_fact_daily` (grain: org × date × integration × external_entity × model × token_type) and bumps `org.data_version` to invalidate caches.
6. **Intelligence jobs** run after each successful sync: anomalies, forecast refresh, recommendation rules.
7. **Reconciliation:** each month, compare Σ fact cost with the provider-reported invoice total (when available). Show the difference on the Integration Health page.

Retries use exponential backoff with jitter and respect `Retry-After`. A run that is partly done can be resumed from its cursor. Each `sync_run` stores its status, window, row counts, error class and message (with secrets redacted).

---

## 6. Authentication & authorization — **decision needed**

| Option | Pros | Cons |
|---|---|---|
| **A. Managed auth (WorkOS / Auth0 / Clerk)** | Enterprise SSO (SAML/OIDC), SCIM, MFA and audit are ready-made. Faster. Less security risk. | Vendor cost. External dependency. |
| B. Self-built (FastAPI + Argon2 + OIDC via Authlib) | Full control. No vendor fee. | We must build and secure sessions, MFA, reset flows and SAML ourselves. Slower. Higher risk. |

**Recommendation: A, with WorkOS.** It is built for B2B SaaS that will need SSO/SCIM to sell into enterprises. Free/low cost at pilot scale (verify current pricing). Email+password and Google OAuth for the beachhead.
Authorization stays **in our database**: memberships, roles and permissions, enforced by FastAPI dependencies.

**Roles (MVP):** `owner`, `admin`, `finance` (all cost and budgets, no integration secrets), `team_lead` (scoped to their teams), `viewer`. Permissions are fine-grained strings (`spend:read`, `integrations:write`, `budgets:write`, `audit:read`, …) mapped to roles, so custom roles can come later.

---

## 7. Intelligence algorithms (explainable by design)

### 7.1 Spend change explanation (volume / mix / price)
Between period P0 and P1, for items *i* = (model, token_type) within a selected dimension:
- V = token volume, p = effective unit price, s = share of volume.
- **Volume effect** = (V₁ − V₀) × p̄₀, where p̄₀ is the base-period average price.
- **Mix effect** = V₁ × Σᵢ (s₁ᵢ − s₀ᵢ) × p₀ᵢ
- **Price effect** = Σᵢ V₁ᵢ × (p₁ᵢ − p₀ᵢ)
- **New / discontinued items** go into separate buckets. That means items not in both periods, such as a newly adopted model.

The effects sum **exactly** to ΔCost. A property-based test checks this.
Rendered as a waterfall, plus a sentence generated **from a template, not an LLM**.
Seats/subscriptions get their own bucket: seat count change and price change.

### 7.2 End-of-month forecast
`forecast = MTD actual + Σ remaining days × (EWMA daily run-rate over the last 14 days × day-of-week factor)`.
Range = the 10th–90th percentile of backtested residuals. Known fixed charges (seats) are added deterministically.
Always tagged `estimated` and shows its method in a tooltip. The backtested error is shown in the admin view.

### 7.3 Anomaly detection
Per (dimension value, day): robust z = (x − median₂₈) / (1.4826 × MAD₂₈).
Flag when |z| ≥ 3.5 **and** |Δ| ≥ max($50, 10% of the median). Both thresholds are configurable per org.
Each anomaly links to its change explanation for that day.

### 7.4 Recommendations (rules engine)
Each rule outputs: `title`, `entity`, `estimated_monthly_savings_usd`, `confidence` (high/medium/low), `assumptions[]` (name, value, source), `formula`, `evidence_refs[]`.
MVP rules:
- **Unused seat:** no activity for ≥ 30 days (configurable).
- **Duplicate subscription:** the same person holds ≥ 2 seats in the same tool category.
- **Idle API key:** no usage for 30 days. This is a security hygiene item, not a saving.
- **Model-mix candidate:** a high-volume project on model A where a cheaper same-family model exists. Always low/medium confidence, with a note to evaluate quality first.
- **Budget risk:** the forecast is above budget.

---

## 8. Provider integration matrix (MVP + first post-MVP)

> ⚠️ **Everything below comes from my knowledge of public documentation as of mid-2026 and is UNVERIFIED.** In Phase 11 (and for
> OpenAI and Anthropic, earlier) each item is checked against current docs and tested against a real account before
> we claim it works. Nothing ships labelled "supported" until it passes a live test.

| Provider | Auth | Data (expected) | Grain / limits (to verify) | Sync | Notes / risks |
|---|---|---|---|---|---|
| **OpenAI** | Organization **Admin API key** | Usage API (completions, embeddings, images, audio…) grouped by project, API key, model. Costs API by project and line item. | Daily buckets for costs. Usage at minute/hour/day. Pagination. Rate limits per org. | Hourly; daily reconciliation | Admin keys are broad, not read-only. This is a security concern for customers. Document it clearly and recommend a key used only for us, with rotation. |
| **Anthropic** | **Admin API key** | Usage report (messages) grouped by model, workspace, API key, with token types including cache reads/writes. Cost report in USD. | Time buckets, pagination. Data delay of minutes to hours. | Hourly | Workspace → team mapping is natural. Admin key scope concern as above. |
| **GitHub Copilot** | GitHub App (preferred) or fine-grained token with Copilot/org read permission | Seat assignments with last-activity timestamp. Usage metrics (active and engaged users, by editor/language; per-team where available). | GitHub REST rate limits. Metrics may have minimum-user thresholds and a data delay. | Daily | GitHub has been revising its Copilot metrics APIs. Verify which endpoints are current. |
| **Cursor** | Admin API key (team) | Team members, daily usage, spend | To verify | Daily | Business/Teams plan only. Confirm the API exists and its fields. |
| **CSV / manual** | — | Subscriptions (ChatGPT Enterprise/Team, Claude Team/Enterprise, Gemini, others), invoices, org chart | — | On upload | Our universal fallback. Evidence = `measured` (from the customer's own records). |
| Azure OpenAI / AI Foundry | Entra ID service principal (Cost Management Reader) | Cost Management Query API by resource and meter | Cost data delay of ~8–24h | Daily | Post-MVP batch 1. |
| AWS Bedrock | IAM role (cross-account, read-only) | CUR 2.0 / Cost Explorer by usage type; CloudWatch invocation metrics | CUR data delay | Daily | Post-MVP batch 1. |
| Google Gemini / Vertex | Service account | Cloud Billing export to BigQuery | Needs the customer to enable billing export | Daily | Post-MVP batch 1. |
| Google Workspace / Okta | OAuth admin consent | Directory (people → departments). OAuth app grants (shadow AI signal) | — | Daily | Post-MVP. |

For every connector, Phase 11 writes `docs/integrations/<provider>.md` covering: auth, permissions, data available, API limits, rate limits, sync frequency, error handling, freshness and security requirements.

---

## 9. Security architecture

- TLS everywhere. HSTS. Secure, HttpOnly, SameSite cookies (or short-lived bearer tokens with refresh rotation, depending on the auth decision).
- Credential vault: provider keys are encrypted with AES-256-GCM using per-org data keys wrapped by a KMS master key. They are decrypted only inside worker memory and never returned by the API (only `****last4`).
- Audit log (append-only table, no UPDATE/DELETE grants) for: logins, role changes, integration changes, budget/policy changes, exports, recommendation actions.
- Rate limiting on auth and public endpoints. CSRF protection if cookies are used. Strict CSP on both apps.
- Dependency scanning (pip-audit, npm audit, Dependabot). SAST (Semgrep). Secrets scanning in CI.
- Data retention: raw records kept 13 months by default, facts 25 months. Configurable per org.
- SOC 2 readiness is a business milestone (needs a compliance-automation tool plus an auditor). **We will not claim SOC 2 until we have a report.**

---

## 10. Environments & delivery

`local` (docker compose: api, worker, beat, postgres, redis, web) → `staging` → `production`.
CI (GitHub Actions): lint, type-check, unit and API tests, tenant-isolation tests, build, image scan. CD to staging on merge to `main`. Production deploys are promoted manually.
