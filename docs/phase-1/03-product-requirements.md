# 03 — Product Requirements & MVP Prioritization

---

## 1. Product principles (they decide trade-offs)

1. **The ledger is the product.** Every workspace reads from one normalized, attributed fact model.
2. **Evidence on every number.** Each metric is tagged `measured`, `estimated`, `demo` or `stale`, with its source and last-sync time.
3. **USD everywhere.** Every money value is stored as a decimal with explicit `currency = "USD"`. INR is never shown, and nothing is converted automatically.
4. **Read-only by default.** We never change a customer's production systems. Any future write action (for example, revoking a seat) needs explicit per-action authorization and leaves an audit trail.
5. **Metadata, not content.** The MVP never collects prompts or responses.
6. **Explain, don't just plot.** Every chart answers a stated business question, written as its subtitle.

---

## 2. The six workspaces: purpose and MVP depth

| Workspace | Question it answers | MVP depth |
|---|---|---|
| **Visibility** | What AI do we have, who owns it, and is the data flowing? | **Deep.** Inventory of providers, models, keys/projects, apps and seats. Integration health. Asset Graph v1. |
| **Adoption** | Who is using AI, how much, and is it growing? | **Medium.** Active users per tool (from seat and usage APIs). Team and department adoption. Model adoption trends. |
| **Cost** | What are we spending, where, why did it change, and where will it end the month? | **Deepest.** Spend by provider, model, app, department, team, project and key. Input vs output tokens. Trends. Forecast. Budgets. Anomalies. Change explanation. |
| **ROI** | Is the spend worth it? | **Thin and honest.** Cost per active user, cost per 1M tokens, cost per seat used. *Estimated* time saved from visible, editable assumptions. Clearly labelled. |
| **Control** | What rules apply, and who broke them? | **Medium.** Budgets and limits (alerting, not enforcing). Approved-apps registry. Audit log. RBAC. |
| **Optimization** | Where can we save, and how sure are we? | **Medium.** Rules-based recommendations: unused seats, duplicate subscriptions, model-mix candidates, idle keys. Each shows its assumptions. |

Shared across workspaces: **Executive Overview**, **AI Asset Graph**, **Global Command Palette (⌘K)**, **Integrations**, **Settings**.

---

## 3. Feature prioritization

Legend: **MVP** = in the first sellable release (target ~16 weeks). **P-MVP** = post-MVP (months 4–9). **Future** = research, needs validation or new data sources.

### A. AI Asset Graph
| Item | Class | Reasoning |
|---|---|---|
| Nodes: provider, model, API key/project/workspace, application, team, department, person, project | **MVP** | All come from MVP data sources. |
| Node detail panel: spend, trend, relationships, recent activity | **MVP** | This is where the graph earns its place. |
| Edge weights = spend over the selected period | **MVP** | Turns the graph from decoration into analysis. |
| Agents and workflows as nodes | P-MVP | Needs OTel ingestion. |
| Time-travel (graph as of a date) | Future | |

### B. AI Spend Intelligence
| Item | Class | Reasoning |
|---|---|---|
| Spend by provider, model, key, project, team, department | **MVP** | Core. |
| Input / output / cached token cost split | **MVP** | Where provider data allows it. Otherwise derived from catalog prices and labelled *estimated*. |
| Daily trends, month-to-date, previous period | **MVP** | |
| End-of-month forecast with a range | **MVP** | Simple, explainable model (see `04-architecture.md` §7). |
| Budgets and threshold alerts (email + in-app) | **MVP** | |
| Anomaly detection (robust z-score on daily spend per dimension) | **MVP** | Statistical and explainable. No black box. |
| **Spend change explanation (volume / price / mix)** | **MVP** | Our key differentiator. |
| Slack alerts | P-MVP | |
| Cost per customer / per product feature (via a tagging ingest API) | P-MVP | Valuable for AI-native companies. Needs customer instrumentation. |

### C. Model Intelligence
| Item | Class | Reasoning |
|---|---|---|
| Price catalog (input/output/cached, per 1M tokens, effective-dated, with source URL) | **MVP** | Maintained by us and cited. Never invented. |
| Customer-measured cost per 1M tokens, token mix, volume per model | **MVP** | From their own usage data. |
| Latency and error rates | P-MVP | Only available via gateway or OTel data. Provider usage APIs generally don't provide this. |
| Cost per completed task | P-MVP | Needs task or agent spans. |
| Quality vs cost benchmarking (customer evals) | Future | Needs an eval harness. We never fabricate quality scores. |

### D. AI Agent Observability
| Item | Class | Reasoning |
|---|---|---|
| OTel GenAI span ingestion (OTLP endpoint) | P-MVP | Reuse the customer's existing instrumentation. |
| Trace waterfall viewer with cost per span | P-MVP | |
| Native Langfuse / Helicone / LiteLLM connectors | P-MVP | Partner, don't compete. |
| Our own SDK | Future | Only if customers ask for it. |

### E. AI Governance Center
| Item | Class | Reasoning |
|---|---|---|
| RBAC (Owner, Admin, Finance, Viewer, Team Lead) | **MVP** | |
| Audit log of every config change and export | **MVP** | Trust prerequisite. |
| Approved / unapproved / under-review AI app registry | **MVP** | Manual and simple. |
| Department budgets and spending limits (alerting) | **MVP** | |
| Policy violation alerts (for example, "model not on the allow-list used by project X") | P-MVP | Detectable from usage data. |
| Approval workflows (request a new tool or a budget increase) | P-MVP | |
| Enforcement (blocking requests) | Future | Needs a gateway in the request path, which is a different product. |

### F. Optimization Copilot
| Item | Class | Reasoning |
|---|---|---|
| Rules: unused seats (no activity in N days), duplicate subscriptions, idle API keys, budget overrun risk | **MVP** | Deterministic and verifiable. |
| Model-mix candidates ("80% of spend on project X uses model A; model B costs 70% less per token. Evaluate quality before switching.") | **MVP** | Always labelled a candidate. Shows its assumptions. |
| Savings estimates with formula and inputs shown | **MVP** | |
| Recommendation lifecycle: open → accepted → dismissed (with reason) → realized | **MVP** | Realized savings are measured afterwards. |
| Conversational copilot (LLM over the structured ledger, citing rows) | P-MVP | Answers must cite the underlying data. The LLM never computes figures itself. |
| Automatic changes | **Never without explicit per-action authorization** | |

### G. Additional strategic opportunities
| # | Opportunity | Class | Reasoning |
|---|---|---|---|
| 1 | Chargeback / showback by department | **MVP (showback)** / P-MVP (chargeback exports to ERP) | Showback falls straight out of attribution. |
| 2 | Shadow AI discovery | P-MVP (OAuth grants + expense CSV) / Future (browser or network) | Invasive collection is a separate security decision. |
| 3 | AI subscription and license management | **MVP** | Seats + manual subscriptions + renewal dates. |
| 4 | End-of-month forecast | **MVP** | |
| 5 | Integration health monitoring | **MVP** | Sync status, freshness, errors per connector. Essential for trust. |
| 6 | Prompt/response telemetry with privacy controls | Future | High risk and high trust cost. Different buyer. |
| 7 | Model evaluation, quality vs cost | Future | |
| 8 | Policy compliance reporting | P-MVP | |
| 9 | Business outcome attribution | Future | Research problem. Partner with engineering intelligence tools. |
| 10 | Multi-provider usage normalization | **MVP** | It *is* the ledger. |

---

## 4. MVP functional requirements (summary)

**FR-1 Tenancy & identity.** Organizations, users, invitations, roles, teams, departments, people (the employee directory, separate from app users), projects. Every row is scoped by `org_id`.

**FR-2 Integrations.** Connect, test, backfill and schedule syncs for OpenAI (usage + costs), Anthropic (usage + cost reports), GitHub Copilot (seats + metrics) and Cursor (team members + usage/spend). *Each one is subject to Phase 11 verification of the current API.* Also CSV upload for subscriptions, invoices and the org chart. Credentials are encrypted at rest. Each sync records `sync_run` status, row counts and errors.

**FR-3 Normalization.** Raw provider records → `usage_fact_daily` (org, date, provider, model, external entity, token types, requests, cost USD, evidence). Model names are canonicalized through the catalog. Unknown models are kept and flagged, never dropped.

**FR-4 Attribution.** Rules map external entities (API key, provider project, workspace, seat user email) → project / team / department / person. Priority order with an "unattributed" bucket that is always visible.

**FR-5 Cost views.** Filters: period, provider, model, department, team, project. Group-by on any of them. Export CSV. Values come from the API as decimal strings.

**FR-6 Forecast, budgets, alerts, anomalies, explanations.** As in §3-B.

**FR-7 Adoption.** Active users per tool per day/week, adoption % by department (active ÷ headcount), model adoption share.

**FR-8 ROI (thin).** Unit-cost metrics plus an *Estimated value* calculator with customer-entered assumptions (minutes saved per active user per day × loaded hourly cost USD). Always shown as *estimated*.

**FR-9 Control.** RBAC, audit log, app registry, budgets.

**FR-10 Optimization.** Rules engine, recommendation list, savings with assumptions, lifecycle.

**FR-11 Asset Graph, Executive Overview, ⌘K palette.**

**FR-12 Demo mode.** A separate demo organization with seeded data. A persistent "DEMO DATA" banner and a `demo` evidence tag. It can never mix with real data.

---

## 5. Non-functional requirements

| Area | Requirement |
|---|---|
| Security | Tenant isolation via `org_id` + Postgres row-level security. Credentials encrypted with envelope encryption. OWASP ASVS L2 as the target. No secrets in code. |
| Privacy | Metadata only. Data retention configurable per org. Deletion on org closure. |
| Financial correctness | `Decimal` end to end, never float. Reconciliation report: ingested total vs provider-reported total per month, target ±0.5%. Unit tests on every money calculation. |
| Performance | Dashboard API p95 < 500 ms for orgs with ≤ 5M daily fact rows (pre-aggregated). Homepage LCP < 2.0 s on 4G, and the hero graph must not block LCP. |
| Freshness | Data freshness is shown on every view. Usage synced at least hourly where the provider allows it. |
| Accessibility | WCAG 2.2 AA. Every chart has a table view. Full keyboard support. `prefers-reduced-motion` respected. |
| Availability (pilot) | 99.5% target. No formal SLA until enterprise tier. |

---

## 6. Explicitly out of scope for the MVP

Prompt capture · request proxying / gateway · enforcement or blocking · our own tracing SDK · Azure / Bedrock / Vertex (first post-MVP batch) · SAML SSO and SCIM (enterprise tier) · mobile apps · multi-currency (not wanted: USD only).
