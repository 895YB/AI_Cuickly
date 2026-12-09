# 08 — Development Roadmap & Milestones

## 1. Recommended change to the phase order (needs your approval)

The brief puts **real integrations in Phase 11**, after Cost, ROI, Control and Optimization have been built.
That means everything until Phase 11 would be built and validated on demo data. Pilots on demo data validate nothing,
and the normalization model would be designed before we have seen real provider payloads.

**Recommendation:** keep your 13 phases and their gates, but **move the ingestion framework plus the OpenAI and Anthropic connectors
into Phase 5 (Visibility)**. Phase 11 becomes "additional integrations" (Copilot hardening, Cursor, Azure, Bedrock, Vertex, Google Workspace).
Copilot moves to Phase 6 because seat data powers Adoption.

## 2. Phases, scope and estimates

Estimates assume one founder-developer working with me, and include testing. They are rough (±40%).

| Phase | Scope (MVP-focused) | Est. | Gate deliverable |
|---|---|---|---|
| **1. Planning** | These documents | done | Your approval |
| **2. Setup** | Monorepo (`frontend/`, `backend/`, `infra/`). Docker Compose (api, worker, beat, postgres, redis, web). Alembic. Env config (`.env.example`, no secrets). Ruff/mypy/ESLint/Prettier. GitHub Actions CI. `/healthz`, `/readyz`. Git init. | 1 wk | Everything starts with one command. Health checks pass. CI is green. |
| **3. Auth & orgs** | Auth provider integration. Orgs, members, invitations, roles and permissions. Departments, teams, people (CSV import), projects. RLS plus the **tenant-isolation test suite**. Audit log foundation. | 2 wks | Cross-tenant access tests pass. |
| **4. Design system & dashboard** | Tokens, fonts, primitives, app shell, nav, ⌘K, date range, evidence chips, chart kit (validated palette), table, states. Overview shell on demo org. **Marketing homepage (Concept A)**. | 3 wks | Storybook-style component gallery. Homepage reaches Lighthouse ≥ 95 for performance, accessibility and SEO. |
| **5. Visibility + ingestion** ⟵ *moved up* | Connector framework, credential vault, sync runs, raw → normalized → facts. **OpenAI + Anthropic connectors tested against real accounts.** Price catalog. External entities. Attribution rules v1. AI inventory, Integration Health, Asset Graph v1. | 3–4 wks | Real data reconciles to provider-reported totals within ±0.5%. |
| **6. Adoption** | GitHub Copilot connector (seats + metrics). Active-user metrics. Adoption by department. Model adoption. | 2 wks | Pilot org shows real seat activity. |
| **7. Cost** | Cost explorer, breakdowns, token split, **change explanation**, forecast, anomalies, budgets, alerts (email + in-app), CSV export, manual and CSV subscriptions. | 3 wks | Money property tests pass (explanation effects sum exactly to Δ). Forecast backtest reported. |
| **8. ROI (thin)** | Unit metrics. Assumptions editor. Estimated-value view, clearly labelled. | 1 wk | Measured vs estimated are separated everywhere. |
| **9. Control** | Budgets and limits UI, app registry, alert rules, audit log viewer, role management UI. | 1.5 wks | |
| **10. Optimization** | Rules engine (unused seats, duplicates, idle keys, model-mix candidates, budget risk). Recommendation lifecycle. Model comparison lab (price + measured cost). | 2 wks | Every recommendation shows its formula, inputs and sources. |
| **11. More integrations** | Cursor. Azure OpenAI, AWS Bedrock, Google Vertex/Gemini billing. Google Workspace directory. Per-provider docs. | 3–4 wks | Each connector is tested live before being labelled *Available*. |
| **12. Testing & security** | Coverage targets, E2E (Playwright), load tests (k6), security review, dependency and SAST scans, pen-test prep. *(Testing runs in every phase. This phase hardens it.)* | 2 wks | |
| **13. Production** | Cloud infra (IaC), secrets manager/KMS, backups + restore drill, monitoring and alerting, CI/CD promotion, domain, HTTPS, runbooks. | 2 wks | Restore drill passes. On-call runbook exists. |

**MVP = Phases 2–10 ≈ 18–20 weeks.** It is sellable to design partners from about week 12, once Phases 5–7 are done on real data.

## 3. Post-MVP backlog (prioritized by expected value)
1. Slack alerts and a weekly digest
2. Cost per customer / feature via the tagging ingest API (AI-native segment)
3. OTel GenAI span ingestion + trace viewer + cost per agent task
4. Shadow AI signals: OAuth grants (Google Workspace / Okta) + expense CSV
5. Chargeback exports (ERP/CSV formats) for the IT-services segment
6. Conversational copilot over the ledger, with citations
7. Approval workflows, policy-violation alerts
8. SAML SSO + SCIM (enterprise tier)

## 4. Milestones beyond the code
| Milestone | Target |
|---|---|
| 25 discovery interviews done | Week 4 |
| 5 design partners signed | Week 8 |
| First pilot on real data | Week 12 |
| First paid conversion | Week 18–20 |
| Security documentation pack (architecture, data flow, DPA template) | Week 12 |
| SOC 2 Type I readiness started (only if pilots demand it) | Month 6 |
