# Environment variables (production reference)

Source of truth: `backend/app/core/config.py` (API, worker, beat) and `docker-compose.prod.yml`
(compose-level values). The template is `.env.production.example`. In staging and production the
API **refuses to start** when a row marked *enforced* is wrong.

## Site and proxy (compose)

| Variable | Required | Notes |
|---|---|---|
| `DOMAIN` | yes | Public hostname; Caddy gets its certificate. DNS must point here first. |
| `ACME_EMAIL` | yes | Let's Encrypt account email (expiry notices). |
| `CAIRN_VERSION` | recommended | Image tag (release tag or commit) so rollbacks are explicit. |
| `CAIRN_ENV_FILE` | no | Env file for the app containers (default `.env.production`). |
| `WEB_CONCURRENCY` | no | API worker processes; about one per core (default 1). |
| `WORKER_CONCURRENCY` | no | Celery worker processes (default 2). |

## Application

| Variable | Required | Default | Notes |
|---|---|---|---|
| `APP_ENV` | yes | `local` | `production` or `staging` turns on every guard below. `demo` is the public demo ([demo-deployment](demo-deployment.md)): the same guards, guest sign-in only, no vault key needed. |
| `LOG_LEVEL` | no | `INFO` | |
| `LOG_JSON` | yes in prod | `false` | `true`: one JSON object per line. |
| `FRONTEND_URL` | yes | | *Enforced:* `https://`. Used for redirects and invitation links. |
| `CORS_ORIGINS` | yes | | Comma-separated. *Enforced:* each `https://`; `*` is refused everywhere. |
| `API_RATE_LIMIT_PER_MINUTE` | no | 600 | Per signed-in session; 0 turns it off. |
| `MAX_REQUEST_BYTES` | no | 6291456 | Request body cap (Caddy also caps at 7 MB). |
| `READINESS_TIMEOUT_S` | no | 2.0 | Per dependency check in `/readyz`. |

## Sign-in and sessions

| Variable | Required | Notes |
|---|---|---|
| `AUTH_PROVIDER` | yes | *Enforced:* `workos` (development sign-in and guest access are refused). `guest` only with `APP_ENV=demo`. |
| `WORKOS_CLIENT_ID`, `WORKOS_API_KEY` | yes | From the WorkOS **production** environment. |
| `WORKOS_REDIRECT_URI` | yes | `https://DOMAIN/api/v1/auth/callback`. *Enforced:* `https://`. |
| `SESSION_SECRET` | yes | *Enforced:* set, 32+ characters. 48 random bytes recommended. |
| `COOKIE_SECURE` | yes | *Enforced:* `true`. Also turns on HSTS from the API. |
| `SESSION_TTL_HOURS` | no | Default 168 (7 days). |
| `INVITATION_TTL_DAYS` | no | Default 7. |
| `DEMO_GUEST_TTL_HOURS` | demo only | Default 4 (1–72). A guest, its session and its workspace are deleted after this (hourly `cairn.purge_guests`). |
| `DEMO_GUEST_LIMIT_PER_IP_PER_HOUR` | demo only | Default 10. New guests from one address. |
| `DEMO_GUEST_LIMIT_PER_HOUR` | demo only | Default 300. New guests in total, whatever address they claim. |

## Credential vault

| Variable | Required | Notes |
|---|---|---|
| `CREDENTIALS_MASTER_KEY` | yes | *Enforced:* 32 bytes, base64. Wraps each organization's data key. Losing it makes stored provider credentials unreadable (customers reconnect); leaking it, together with a database copy, exposes them. Keep it apart from database backups. |

## Database

| Variable | Required | Default | Notes |
|---|---|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | bundled DB | | Owner account; migrations and backups use it. |
| `APP_DB_USER`, `APP_DB_PASSWORD` | bundled DB | `cairn_api` | Least-privilege API login; row-level security applies to it. |
| `DATABASE_URL` | managed DB | built from the above | API connection (`postgresql+asyncpg://`). |
| `MIGRATION_DATABASE_URL` | managed DB | built from the above | Owner connection for `alembic`. |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` | no | 10 / 10 | Per process. Keep `WEB_CONCURRENCY × (size + overflow)` + worker connections under `max_connections`. |
| `DB_POOL_TIMEOUT_S` | no | 10 | Wait for a free connection, then 503. |
| `DB_POOL_RECYCLE_S` | no | 1800 | Replace older connections. |
| `DB_STATEMENT_TIMEOUT_MS` | no | 30000 | Per statement for API requests; 0 = no limit. |

## Redis and background jobs

| Variable | Required | Default | Notes |
|---|---|---|---|
| `REDIS_PASSWORD` | bundled Redis | | Required by the bundled Redis. |
| `REDIS_URL` | managed Redis | built from the above | Use `rediss://` for TLS. |
| `SYNC_INTERVAL_MINUTES` | no | 60 | How often each integration syncs. |
| `INITIAL_BACKFILL_DAYS` | no | 90 | History read on first sync. |
| `SYNC_OVERLAP_DAYS` | no | 3 | Recent days re-read on every sync. |
| `TASK_TIME_LIMIT_S` | no | 1500 | Hard limit per task (120–1740 s; under the 30-minute sync lock). |
| `JOB_HEARTBEAT_MAX_AGE_S` | no | 900 | `/healthz/jobs` turns 503 after this. |

## Data retention

| Variable | Required | Default | Notes |
|---|---|---|---|
| `DEMO_REQUEST_RETENTION_DAYS` | no | 365 | "Book a demo" submissions (name, email, IP) older than this are deleted nightly. |

Raw provider records are deleted nightly (03:30 UTC, `cairn.purge_expired`) once they are older
than their organization's `organizations.retention_days` (395 days by default, about 13 months;
set per organization in the database, `0` keeps them). The daily totals every page reads
(`usage_facts_daily`) are kept until the organization is deleted. Deleting an organization
(Settings → Organization, owners only) removes all of its data at once. Backups keep deleted data
until they expire (`BACKUP_RETENTION_DAYS`).

## Backups (bundled `backup` service)

| Variable | Default | Notes |
|---|---|---|
| `BACKUP_HOUR_UTC` | 3 | Hour of the nightly `pg_dump`. |
| `BACKUP_RETENTION_DAYS` | 14 | Older dumps are deleted. |
| `BACKUP_MAX_AGE_HOURS` | 26 | The service turns unhealthy when the newest dump is older. |

## Email, security contact, connectors

| Variable | Notes |
|---|---|
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_STARTTLS`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | Alert email. Empty host: alerts stay in-app and record "email not configured". |
| `SECURITY_CONTACT` | `mailto:` or `https:` URI published at `/.well-known/security.txt`. Unset: 404. |
| `SECURITY_POLICY_URL` | Optional `Policy:` line in security.txt. |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`, `AWS_PRINCIPAL_ARN` | Cairn's own AWS identity, used only to assume customers' read-only roles (Bedrock). Empty: that connector is unavailable. |
| `OPENAI_BASE_URL`, `ANTHROPIC_BASE_URL`, `GITHUB_API_URL` | Leave at their defaults in production (tests point them at fakes). |

## Build-time (web image)

| Argument | Notes |
|---|---|
| `SITE_URL` | Set by compose to `https://DOMAIN`: canonical URL, `og:url`, `sitemap.xml`. |
| `VITE_API_BASE_URL` | Leave empty (same origin). Never put a secret in any `VITE_*` value: it ships to browsers. |
