# Phase 1 — Startup & Product Planning

**Status:** Delivered and **approved 2026-12-09** (see `docs/adr/0001-phase-1-decisions.md`).

| # | Document | Contents |
|---|---|---|
| 01 | [Product strategy](01-product-strategy.md) | Challenge of the brief, buyers/users, alternatives, competitor analysis, segment scoring, positioning, differentiation, business model hypotheses, naming risk |
| 02 | [Validation plan](02-validation-plan.md) | Riskiest assumptions, 22 interview questions, evidence rules, go/pivot/kill criteria, pilot program |
| 03 | [Product requirements](03-product-requirements.md) | Principles, six workspaces' MVP depth, MVP / post-MVP / future classification of every feature, functional + non-functional requirements |
| 04 | [Architecture](04-architecture.md) | Stack decisions, system diagram, module layout, tenancy/RLS, USD money handling, ingestion pipeline, auth options, explainable algorithms, integration matrix, security |
| 05 | [Data model](05-data-model.md) | ER diagram (Mermaid), table notes, post-MVP tables, indexing |
| 06 | [API specification](06-api-spec.md) | Conventions, all MVP endpoints, example payload |
| 07 | [Design direction](07-design-direction.md) | 3 homepage concepts + recommendation, section order, responsive, assets, tokens, validated chart palette, evidence grammar, typography, nav, screens, signature components |
| 08 | [Roadmap](08-roadmap.md) | Phase plan with estimates, recommended re-ordering, post-MVP backlog, business milestones |

## Decisions I need from you before Phase 2

1. **Beachhead segment:** software companies (AI-native + SaaS-with-AI), 50–1,000 employees, $10k–$500k/month AI spend. Approve or change?
2. **Product name:** stop using anything close to "Guickly" (the folder name `Ai_Cuickly` is one letter away). Keep the codename *Cairn* for now, or choose another?
3. **Phase re-order:** move the OpenAI + Anthropic connectors into Phase 5 so pilots run on real data?
4. **Authentication:** managed (WorkOS, recommended) or self-built?
5. **Homepage concept:** Concept A, "The Living Ledger"?
6. **Positioning:** lead with "AI Spend Intelligence" (the ledger is the wedge), with governance and observability as later expansion?
