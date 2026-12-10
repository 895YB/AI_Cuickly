# Backup and restore

## What must be backed up

| Item | Where | How |
|---|---|---|
| PostgreSQL (all customer data) | `pgdata` volume | `backup` service: nightly `pg_dump`, retained 14 days |
| `CREDENTIALS_MASTER_KEY` | `.env.production` | Password manager, **separately** from database backups |
| `.env.production` (other secrets) | host | Password manager |
| Redis | `redisdata` volume | Not needed: queued tasks are re-created by the next schedule; rate-limit counters are disposable |
| Caddy certificates | `caddy_data` volume | Not needed: re-issued automatically |

A database backup without the master key restores everything except stored provider
credentials (customers reconnect their integrations). The master key without a backup is
useless. Keep them apart, so one leak does not expose both.

## The bundled backup service

`infra/backup/backup.sh` in the `backup` container (`docker-compose.prod.yml`):

- takes one backup at start and then one each night at `BACKUP_HOUR_UTC`;
- writes `pg_dump --format=custom` (compressed) to the `backups` volume, verifies the archive
  is readable (`pg_restore --list`), and only then gives it its final name;
- keeps ownership and grants (the API role's privileges come from migrations);
- deletes dumps older than `BACKUP_RETENTION_DAYS`;
- logs `backup_succeeded` / `backup_failed` as JSON lines.

It connects as the owner/superuser because tenant tables **force** row-level security:
`pg_dump` refuses to dump them for a role without `BYPASSRLS` (rather than silently dumping
nothing). The API role must never be given `BYPASSRLS`.

**Off-site copies are required.** A volume on the same host does not survive losing the host.
Copy `/var/lib/docker/volumes/cairn-prod_backups/_data/` to object storage with versioning or
object lock (e.g. a nightly `rclone copy` or `aws s3 sync` from the host's cron), encrypted, in
another region. This is not automated in the repository because it depends on the provider.

Managed databases: use the provider's automated backups with point-in-time recovery, and keep
the restore drill below.

## Monitoring backups

The `backup` container's health check (`backup.sh check`) fails when the newest successful
backup is older than `BACKUP_MAX_AGE_HOURS` (default 26). `docker compose … ps` shows it as
`unhealthy`; alert on it (see [monitoring.md](monitoring.md)). Also alert on the log event
`backup_failed`.

## Taking a backup now

```bash
docker compose --env-file .env.production -f docker-compose.prod.yml exec backup /bin/sh /backup/backup.sh once
```

## Restoring

**Restore drill (monthly, and before trusting a new setup):** restore the newest dump into a
scratch database and compare it, without touching production:

```bash
docker compose … exec backup sh -c '
  latest=$(ls -t /backups/cairn-*.dump | head -1)
  createdb cairn_restore_check
  pg_restore --exit-on-error -d cairn_restore_check "$latest"
  psql -d cairn_restore_check -tAc "SELECT version_num FROM alembic_version"
  psql -d cairn_restore_check -tAc "SELECT count(*) FROM organizations"
  dropdb cairn_restore_check'
```

`infra/smoke/prod-smoke.sh` runs this check in CI (schema revision, policy count, API grants).

**Full restore after data loss** (this replaces the production database: get the owner's go-ahead):

1. Stop everything that writes: `docker compose … stop api worker beat`.
2. Keep the damaged database for investigation: `docker compose … exec backup sh -c 'psql -d postgres -c "ALTER DATABASE cairn RENAME TO cairn_damaged_$(date +%Y%m%d)"'`.
3. Create an empty one and restore:
   ```bash
   docker compose … exec backup sh -c '
     createdb cairn
     pg_restore --exit-on-error -d cairn /backups/cairn-YYYYMMDDTHHMMSSZ.dump'
   ```
   Roles are cluster-wide and already exist on the same server. On a **new** server, create
   them first exactly as `infra/postgres/01-init.sh` does, with the same `APP_DB_PASSWORD`.
4. Start: `docker compose … up -d`. `migrate` brings the schema to the code's head if the
   dump is older; `/readyz` must say `ready`.
5. Tell affected customers what was lost: everything after the dump's timestamp. Provider
   spend is re-read automatically (each integration re-syncs its overlap window; trigger
   **Sync now** for longer gaps), but manual entries (budgets, subscriptions, decisions) made
   after the dump are gone.

Recovery point objective with the bundled service: up to 24 hours. Recovery time: minutes for
small databases. Use a managed database with point-in-time recovery for a better RPO.
