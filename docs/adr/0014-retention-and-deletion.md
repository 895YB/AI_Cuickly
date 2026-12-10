# ADR 0014: Data retention and deletion

**Status:** accepted for review (final readiness pass, 2026-12-10)

## Context

The requirements promise configurable retention and "deletion on org closure"
(`docs/phase-1/03-product-requirements.md`). Before this change `organizations.retention_days`
existed but nothing used it, there was no way to delete an organization or an account, and
sessions (with IP addresses) and demo requests were kept forever.

## Decisions

1. **Organization deletion is one `DELETE` of the organizations row.** Every tenant table
   references it with `ON DELETE CASCADE`, directly or through its integration, subscription or
   app; a test asserts that no row with that `org_id` survives in any table, and that another
   organization is untouched. Owners only, with the name typed back (UI and API).
2. **The audit log goes with the organization.** Deletion must be complete. The record of the
   deletion is the structured log line `org.deleted`. Accepted risk, listed in the threat model.
3. **Account deletion is refused while the person is an organization's only owner,** so no
   organization is left ownerless. Their audit entries stay with the actor set to null.
4. **Retention runs nightly in one SECURITY DEFINER function,** `cairn_purge_expired()`, the
   same pattern as `cairn_due_integrations()`: the API role still cannot read across
   organizations or delete demo requests. Owner-only policies let the function work under
   forced row-level security. It refuses a retention of less than one day.
5. **Only raw provider records expire by default.** The daily totals every page, forecast and
   ROI figure reads are kept until the organization is deleted; purging them would silently
   change historical numbers.

## Consequences

Backups still contain deleted data until they expire (`BACKUP_RETENTION_DAYS`). There is no
self-service full export yet, and retention is changed in the database, not the app; both are
listed in `docs/legal/data-handling.md` as not yet supported.
