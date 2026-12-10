# Production deployment

Cairn ships one production configuration: `docker-compose.prod.yml` on a single Linux host,
with Caddy in front for HTTPS. It suits a first production deployment and pilots. The same
images run on any container platform (ECS, Cloud Run, Kubernetes); the rules in
[What any platform must provide](#what-any-platform-must-provide) still apply there.

Nothing in this repository deploys anything by itself. Choosing and paying for hosting,
DNS and SMTP is the owner's decision.

## Topology

```
internet ──80/443──> caddy ──> web:8080   static app (nginx, non-root, read-only)
                          └──> api:8000   /api/*, /healthz, /healthz/jobs, /readyz,
                                          /.well-known/security.txt
worker (Celery) ─┐
beat (Celery) ───┼──> redis (password, append-only)    postgres (volume)
backup ──────────┘                                       └──> backups volume (nightly pg_dump)
```

Only Caddy publishes ports. The app and API share one origin, so the session cookie stays
first-party and the Content-Security-Policy's `connect-src 'self'` holds.

## Host requirements

- Linux x86-64 with Docker Engine 25+ and the Compose plugin; 2 vCPU and 4 GB RAM is
  enough for a pilot (one API worker per core: `WEB_CONCURRENCY`).
- A DNS A/AAAA record for `DOMAIN` pointing at the host **before** the first start
  (Caddy needs it to get the certificate).
- Inbound 80 and 443 open (80 is for the ACME challenge and the HTTPS redirect). SSH
  restricted to your addresses. Nothing else.
- Disk for Postgres, Redis, backups and images; copy backups off the host (see
  [backup-restore.md](backup-restore.md)).

## Staging first

Deploy every release to staging before production: the same compose file with
`.env.staging` on its own host. See [staging.md](staging.md).

## First deployment

1. **Accounts you need first:** a WorkOS production environment (redirect URI
   `https://DOMAIN/api/v1/auth/callback`), an SMTP provider for alert email, and an
   address for security reports.
2. **Get the code** at a release tag: `git clone … && git checkout vX.Y.Z`.
3. **Configure:** `cp .env.production.example .env.production && chmod 600 .env.production`,
   then fill in every value ([environment.md](environment.md)). Generate secrets on the
   host, never reuse them across environments, and store copies of `SESSION_SECRET`,
   `CREDENTIALS_MASTER_KEY` and the database passwords in your password manager.
4. **Check before starting:**
   ```bash
   docker compose --env-file .env.production -f docker-compose.prod.yml config --quiet
   ```
5. **Start:**
   ```bash
   docker compose --env-file .env.production -f docker-compose.prod.yml up -d --build
   ```
   `migrate` runs `alembic upgrade head` once, then `api`, `worker` and `beat` start.
   The API refuses to start with unsafe settings (development sign-in, short session
   secret, insecure cookies, `http://` URLs, a missing vault key).
6. **Verify:** `https://DOMAIN/readyz` is `ready`; `https://DOMAIN/healthz/jobs` turns
   `ok` within about 5 minutes (beat's first heartbeat); sign in; `docker compose … ps`
   shows `api`, `worker` and `backup` healthy. The same checks are automated in
   `infra/smoke/prod-smoke.sh` (run it on a separate machine or before the real start:
   it uses ports 80/443 and its own throwaway settings).
7. **Monitoring:** add the checks in [monitoring.md](monitoring.md) to an uptime service.

## Releasing a new version

1. Run through [release-checklist.md](release-checklist.md); CI must be green on the commit.
2. On the host: `git fetch --tags && git checkout vX.Y.Z`, set `CAIRN_VERSION=vX.Y.Z` in
   `.env.production`, then `docker compose --env-file .env.production -f docker-compose.prod.yml up -d --build`.
   Compose rebuilds, runs migrations, and replaces containers; `api` stops gracefully (in-flight
   requests finish, `--timeout-graceful-shutdown`) and the worker finishes running tasks
   (unfinished ones are redelivered).
3. Open browser tabs that still run the old version reload once when they request a code
   chunk that no longer exists.
4. Verify as in step 6 above.

**Rollback:** check out the previous tag and set its `CAIRN_VERSION`, then start again. If the
new release included a migration, read [migrations.md](migrations.md#rolling-back) first: the old
code may not run against the new schema, and downgrading can drop data.

Rebuild at least monthly even without a release, to pick up base-image security fixes (Trivy
in CI reports them).

## Managed Postgres and Redis

Preferred once there are paying customers (point-in-time recovery, failover, patching):

1. Create PostgreSQL 16 and Redis 7 with TLS and authentication, reachable only from the host.
2. In the database, create the roles exactly as `infra/postgres/01-init.sh` does (`cairn_app`
   NOLOGIN; the API login with `NOSUPERUSER NOBYPASSRLS IN ROLE cairn_app`). The migration
   user owns the tables. The API role must never be the table owner or have `BYPASSRLS`.
3. Set `DATABASE_URL`, `MIGRATION_DATABASE_URL` and `REDIS_URL` (`rediss://` for TLS) in
   `.env.production`.
4. Remove `postgres`, `redis` and `backup` from the stack with an override file that also
   drops their `depends_on` entries, and use the provider's backups instead (with
   point-in-time recovery). Keep the restore drill in [backup-restore.md](backup-restore.md).

## What any platform must provide

- HTTPS termination, HTTP→HTTPS redirect, HSTS; `/api/*`, `/healthz*`, `/readyz` and
  `/.well-known/security.txt` routed to the API, everything else to the web image.
- The proxy must overwrite `X-Forwarded-For` with the real client address, and the API must
  trust it only from the proxy (`FORWARDED_ALLOW_IPS`), so rate limits and audit logs see clients.
- Load-balancer health check: `/healthz` (liveness) and `/readyz` (readiness). Do **not** use
  `/healthz/jobs` for routing: a stopped worker must not take the API out of service.
- Exactly one `beat` process. Any number of `api` and `worker` replicas.
- `migrate` runs to completion before new `api`/`worker` versions start.
- Secrets from the platform's secret manager as environment variables, never baked into images.
- Container logs (JSON lines) shipped to your log service.
