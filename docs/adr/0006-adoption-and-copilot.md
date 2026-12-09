# ADR 0006 — Adoption and the GitHub Copilot connector

**Status:** accepted for Phase 6 · **Date:** 2026-12-09

## Context

Phase 6 adds adoption: who holds an AI tool seat, who uses it, what they use, and which seats sit idle, by department.
The first seat-based source is GitHub Copilot. Its usage data moved in 2025–2026 from aggregate JSON endpoints to
per-day NDJSON reports behind signed links (`/copilot/metrics/reports/users-1-day`), available from 2025-10-10 for
about a year.

## Decisions

1. **Seat tools are integrations, not a second system.** Copilot uses the same vault, scheduler, sync runs, health and
   raw-record store as OpenAI and Anthropic. `integrations.account` holds the GitHub organization login.
2. **Separate tables for people-level data.** `seats` (current assignment, kept as `removed` when GitHub stops listing
   it) and `user_activity_daily` (one row per user per day, rebuilt from raw records for each sync window, so re-syncs
   replace and never duplicate). Both have row-level security like every tenant table.
3. **Copilot is not spend.** The API reports no seat price, so Copilot rows never enter `usage_facts_daily` and the
   reconciliation check does not apply (`provider_total` is `None`). Seat cost waits for Phase 7, from prices the
   customer enters, labelled as such.
4. **"Active" means real use.** A user/day is active only with interactions, code generations, or chat/agent/CLI use.
   Report rows with only telemetry are kept but not counted.
5. **Identity: exact match or explicit link only.** A GitHub login maps to a person when the person's `external_id`
   equals it (case-insensitive) or an admin creates an `identity_links` row. No fuzzy matching on names or emails.
6. **Per-person data follows `members:read`.** The adoption endpoint returns idle-seat and login lists only to roles that
   can see members; viewers get aggregates. Linking needs `directory:write`, and links and unlinks are audited.
7. **The token never leaves the API host.** Report files are fetched with a second HTTP client that has no
   credentials, HTTPS only. A test asserts the storage host never receives an `Authorization` header.
8. **Missing reports are an error, not zero.** If GitHub has no report for any day of a window of 3+ days, the sync fails
   with a message about the "Copilot usage metrics" policy instead of recording zero adoption.
9. **Demo adoption is deterministic and labelled.** The demo workspace gets invented seats and activity from a seeded
   generator (same organization and range → same numbers), always marked DEMO. Real organizations without Copilot get
   an empty state, never sample data.

## Consequences and deferrals

- Department figures are only as good as the directory: seats with no matching person show as *Not in the directory*.
- Team-level reports (GitHub omits teams under 5 seats), language breakdowns, pull-request metrics and enterprise-level
  reports are not used yet.
- Other seat tools (Cursor, ChatGPT Enterprise, Claude for Work) arrive in Phase 11 through the same tables.
- Seat cost, unused-seat savings and "cancel this seat" recommendations belong to Phases 7 and 10; Cairn never changes
  seats itself.
