# Database migrations

Migrations live in `backend/alembic/versions/` (one per phase so far: `0001`–`0010`). They run
as the schema owner (`MIGRATION_DATABASE_URL`); the API connects as the least-privilege role.
Row-level security policies, grants to `cairn_app`, and the `SECURITY DEFINER` function used
by the scheduler are all created by migrations, so the schema is never edited by hand.

## How they run

- **Production:** the `migrate` service runs `alembic upgrade head` on every
  `docker compose … up`; `api`, `worker` and `beat` start only after it succeeds.
- **Readiness:** `/readyz` reports `not_ready` while the database revision differs from the
  code's head, so a load balancer keeps traffic on the old version until migrations finish.
- **Check what would run:** `docker compose … run --rm migrate alembic current` and
  `alembic history --verbose`.

## Writing a migration

1. Change the models, then generate a draft as the owner:
   `docker compose exec api sh -c 'DATABASE_URL=$MIGRATION_DATABASE_URL alembic revision --autogenerate -m "…"'`.
2. Edit it by hand. Every new tenant table needs `org_id`, `ENABLE` and `FORCE ROW LEVEL
   SECURITY`, a policy on `app.current_org`, grants to `cairn_app`, and composite foreign keys
   `(org_id, id)` for references between tenant tables. Copy the pattern from `0006_cost.py`.
3. Write a working `downgrade()`.
4. CI then proves it (all must pass):
   - `alembic check`: the models and migrations describe the same schema;
   - `alembic upgrade head → downgrade base → upgrade head` on an empty database;
   - `test_every_tenant_table_has_forced_row_level_security` and the tenant isolation tests.

**Rules for production-safe migrations**

- Additive first: add nullable columns or columns with defaults; backfill in batches; make
  them required in a later release. Never rename or drop a column that the previous release
  still reads, since during a deployment old and new code briefly overlap.
- `CREATE INDEX CONCURRENTLY` (in an `autocommit_block()`) for tables that may be large
  (`usage_facts_daily`, `raw_usage_records`, `audit_events`).
- No data rewrites of a large table in a single transaction.

## Rolling back

Prefer **rolling forward** (a new migration that fixes the problem). Downgrades exist and are
tested on an empty database, but on real data a downgrade can drop columns and tables, and their
data with them.

If a rollback is unavoidable:

1. Take a backup first: `docker compose … exec backup /bin/sh /backup/backup.sh once`.
2. Stop writers: `docker compose … stop api worker beat`.
3. `docker compose … run --rm migrate alembic downgrade <previous revision>`.
4. Check out the previous release and start it.
5. If the downgrade itself fails, restore the backup from step 1 ([backup-restore.md](backup-restore.md)).

## Recovery

- **Migration failed halfway:** PostgreSQL runs each Alembic migration in a transaction, so a
  failed one leaves the previous revision in place. Read the `migrate` logs, fix, release again.
- **`/readyz` says "migrations pending"** after a deployment: `migrate` did not finish. Check
  `docker compose … logs migrate`.
