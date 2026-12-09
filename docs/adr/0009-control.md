# ADR 0009: Control records decisions, scopes team leads, and routes alerts by rule

**Status:** Proposed (Phase 9, awaiting approval) · **Date:** 2026-12-09

## Context
Phase 9 (Control) covers budgets and limits, an approved-apps registry, alert rules, the audit log and role
management. Phase 7 deferred two items here: team leads still read the whole organization's spend, and alerts
had no rules engine. The roadmap left the Phase 9 gate blank; this ADR proposes one.

## Decisions
1. **Alerting, never enforcing.** Cairn records decisions and raises alerts. It never blocks an app, revokes a key
   or changes a provider, and the UI says so. "Limits" are budgets with alert thresholds.
2. **Team leads see only their teams' spend.** A `team_scopes` table maps a team lead to teams. The shared ledger
   gains `scoped(teams)`, which keeps only lines owned by those teams (a team, or a project of the team), so every
   Cost, ROI and Overview figure, the CSV export and anomalies are scoped in one place. Unattributed spend belongs
   to no team and is not shown to them. Budgets, subscriptions and budget alerts are filtered the same way.
   Organization-wide views (Visibility inventory, Asset Graph) return 403 for team leads and are hidden from their
   navigation; seat-tool ROI and API-model spend in Adoption are left out. **A team lead with no teams sees no
   spend** (least privilege). Changing a member's role away from team lead deletes their scopes.
3. **App registry.** `ai_apps` holds one decision per app: approved, under review, not approved or retired, with
   category, owner team, review-by date and a decision note. Who decided and when is recorded. Apps link to the
   data that shows them in use through `ai_app_sources` (an integration or subscription; in the demo, a provider).
   Each source belongs to at most one app, so spend per app is never double-counted. Sources with no app are listed
   as "In your data, not in the registry". This is not shadow-AI discovery: it only covers connected integrations
   and entered subscriptions.
4. **New permission `apps:write`** (owner, admin). Finance manages money (`spend:write`), not app approval.
5. **Alert rules** (`alert_rules`, one row per organization and kind, defaults in code): whether each kind fires,
   whether it emails, and which roles. Five kinds: budget threshold, budget forecast, anomaly, spend on an app
   that is not approved (once per app per month) and failing integration (once per integration per failed day).
   Team leads may be selected only for budget kinds, and are emailed only about budgets for their own teams.
   Rules are evaluated after every sync, including failed ones. Channels: in-app and email (Slack is post-MVP).
6. **Every Control change is audited:** `app.created`, `app.updated`, `app.status_changed`, `app.deleted`,
   `alert_rule.changed`, `member.team_scope_changed` (role changes and budgets were already audited).
7. **One place in the UI.** `/app/control` has Budgets (moved from Cost; old links redirect), Apps, Alert rules,
   Access (role matrix and team-lead teams) and Audit log tabs.
8. **Proposed gate:** every Control change is role-checked and audited, and a team lead's spend views contain only
   their own teams (tests: `backend/tests/test_control.py`).

## Deferred
Custom roles; per-person scopes for departments; policies and approval workflows; automatic discovery of unknown
AI apps (OAuth grants, expenses: post-MVP); Slack and webhook channels; alert digests.
