# Monitoring and troubleshooting

Cairn exposes health endpoints and writes structured JSON logs. It does not bundle a monitoring
vendor: point any uptime checker and log service at the signals below. None of these is set up
until the owner chooses services; this page says what to watch.

## Health endpoints

| Endpoint | Meaning | 200 | 503 | Use it for |
|---|---|---|---|---|
| `/healthz` | API process is up (touches nothing) | ok | — | Liveness, restarts |
| `/readyz` | Postgres reachable, schema at the code's head, Redis reachable | `ready` | `not_ready` | Load balancer readiness; uptime alert |
| `/healthz/jobs` | The worker ran beat's 5-minute heartbeat within `JOB_HEARTBEAT_MAX_AGE_S` (15 min) | `ok` | `stale` | Uptime alert for background jobs (not for routing) |

In production `/readyz` hides failure details (they are public). The details are logged as
`readiness_failed` with the failed checks.

## Alerts to configure

| Signal | Condition | Severity |
|---|---|---|
| `https://DOMAIN/readyz` | non-200 for 2 minutes | Page |
| `https://DOMAIN/` | non-200, or certificate expires in < 14 days | Page |
| `https://DOMAIN/healthz/jobs` | non-200 for 15 minutes | Urgent: no provider syncs or alerts are running |
| `backup` container health | `unhealthy` (newest backup > 26 h old) | Urgent |
| Log event `unhandled_exception` | any (group by `error` and `path`) | Ticket; page if > 10/min |
| Log event `database_unavailable` | > 5/min | Page |
| Log event `backup_failed` | any | Urgent |
| Log event `sync.unexpected_error` | any | Ticket |
| Log event `sync.failed` | one integration failing 3 syncs in a row, or many integrations at once (provider outage) | Ticket / Urgent |
| Request log `status` ≥ 500 | > 1% of requests over 5 min | Page |
| Request log `duration_ms` p95 | > 800 ms for 10 min (k6 baseline: `loadtest/README.md`) | Ticket |
| Log event `rate_limit_unavailable` | any (limits are failing open: Redis trouble) | Urgent |
| Host disk | > 80% (Postgres, backups, logs) | Urgent |
| Postgres connections | > 80% of `max_connections` | Ticket |

Integration sync failures are customer-facing and already alerted **in the product**: the
Integrations page shows each sync's status and reconciliation, and Control's alert rules email
the chosen roles when an integration keeps failing. Operators can alert across all organizations on the worker
log events `sync.failed` (provider or credential errors, with `error_class`) and
`sync.unexpected_error` (a bug: traceback included).

## Logs

- Every API request: one JSON line with `request_id`, `method`, `path`, `status`,
  `duration_ms`, `client`. Errors returned to users carry the same id as `trace_id`, so a
  customer's "Trace 3f2a…" finds the log line.
- Unexpected errors: `unhandled_exception` with the exception type and traceback. The
  response says only "Something went wrong" plus the trace id.
- Credentials never appear in logs: connector errors are scrubbed of secrets, readiness
  logs only exception class names, and the Redis URL is masked by Celery.
- Docker keeps 5 × 20 MB per container (`json-file`). Ship logs to a service for retention.

**Error tracking:** the integration point is the log stream. Any service that ingests JSON
logs (Datadog, Grafana Loki, CloudWatch, Better Stack, or Sentry through a log drain) can
alert on `event = "unhandled_exception"`. The frontend reports render errors to the browser
console. Source maps are generated (`sourcemap: "hidden"`) but not served; upload them from
the build stage if you add a browser error tracker.

## Database monitoring

- `docker compose … exec postgres psql -U $POSTGRES_USER -d cairn` then:
  - connections: `SELECT count(*), state FROM pg_stat_activity GROUP BY state;`
  - slow queries now: `SELECT now()-query_start AS age, left(query,120) FROM pg_stat_activity WHERE state='active' ORDER BY age DESC LIMIT 10;`
  - largest tables: `SELECT relname, pg_size_pretty(pg_total_relation_size(relid)) FROM pg_catalog.pg_statio_user_tables ORDER BY pg_total_relation_size(relid) DESC LIMIT 10;`
- API statements are cancelled after `DB_STATEMENT_TIMEOUT_MS` (30 s); they surface as 503s
  and `database_unavailable` log lines.
- Managed databases: enable the provider's metrics and `pg_stat_statements`.

## Troubleshooting

| Symptom | Check | Usual cause and fix |
|---|---|---|
| `/readyz` 503 | `docker compose … logs api \| grep readiness_failed` | `database`: Postgres down or out of connections. `migrations pending`: `migrate` failed (`logs migrate`). `redis`: Redis down or wrong `REDIS_PASSWORD`. |
| API container restarting | `docker compose … logs api` | A settings guard refused to start (the message names the variable). |
| `/healthz/jobs` 503 | `ps`; `logs worker beat` | Beat or worker stopped, or Redis unreachable. Restart: `docker compose … up -d worker beat`. Only one beat may run. |
| Integrations stuck "syncing" | worker logs for the integration id | A sync holds its lock for at most 30 minutes; tasks are killed after `TASK_TIME_LIMIT_S`. A provider outage shows as `failed` with the provider's message. |
| Users see "A new version is available" | — | Expected once after a release in tabs opened before it. |
| 429 for many users at once | `client` in request logs | All requests appear to come from one address: the proxy is not forwarding client IPs (see deployment.md). |
| Sign-in loops back to login | browser devtools, cookies | `FRONTEND_URL`/`WORKOS_REDIRECT_URI` do not match the domain, or the site is not on HTTPS (`COOKIE_SECURE=true`). |
| Certificate errors | `logs caddy` | DNS not pointing at the host, or port 80 blocked (ACME challenge). |
| Alert emails not arriving | alert detail in the app shows email status | `SMTP_*` settings; the provider's sending logs. |
| `backup` unhealthy | `logs backup` | Disk full, or Postgres credentials changed. Take one now with `backup.sh once`. |
