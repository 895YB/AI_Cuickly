# ADR 0013: Production readiness (Phase 13)

Status: accepted, 2026-12-10 (approved by the owner; real provider validation, the external
penetration test and the production deployment remain launch blockers)

## Context

Phases 1–12 delivered the product and its tests, but only a development stack existed: the
production web image served static files with no route to the API (which the app and its
Content-Security-Policy expect on the same origin), there was no HTTPS, backup or production
configuration, and no operations documentation. Phase 13 makes Cairn deployable and operable,
without deploying it: hosting, domains and accounts are the owner's decisions.

## Decisions

1. **One production configuration: `docker-compose.prod.yml` on a single host, Caddy in
   front.** Caddy terminates HTTPS with automatic certificates, redirects HTTP, and routes
   `/api`, health paths and `security.txt` to the API and everything else to the web image,
   keeping one origin. Only Caddy publishes ports; Redis requires a password; containers run
   read-only, non-root, with all capabilities dropped. Managed Postgres and Redis are
   documented as the next step, not required.
2. **Verified by running it.** `infra/smoke/prod-smoke.sh` starts the production stack with
   `DOMAIN=localhost` and checks 16 things (HTTPS redirect, headers, no dev sign-in or API docs,
   no source maps, worker round trip, backup restored into a scratch database). It runs in CI
   (`prod-smoke` job). Its first run found a release blocker: the production lock lacked
   `packaging`, which Celery's Redis transport imports, so the worker and beat could not start
   (development and CI used the dev lock, which has it). It is now a declared dependency, and CI
   imports the worker from the production image.
3. **Backups as a service with a health check.** A `backup` container takes a nightly
   `pg_dump` (verified readable, retained 14 days) as the owner, because forced row-level
   security makes `pg_dump` refuse to dump tenant tables for other roles. Ownership and grants
   are kept: a first draft dropped them, and the restore test showed the API role would have
   lost access to every table. The container turns unhealthy when the newest backup is older
   than 26 hours; that is the backup monitor. Off-site copies are the owner's to set up.
4. **Failures become clear responses, logged once.** Unique-constraint races return 409
   instead of 500, database outages return 503 with `Retry-After`, and any other exception
   returns problem+json 500 with the request's trace id. Every unexpected exception is logged
   as `unhandled_exception` with its traceback: that log event is the integration point for
   error tracking. No vendor SDK is bundled.
5. **Bounded resources.** The connection pool is configurable, connections are recycled, and
   API statements are cancelled after 30 s. Redis calls time out after 2 s (rate limits fail
   open as before). Celery tasks have soft and hard time limits below the 30-minute sync lock,
   tasks lost with a worker are redelivered (syncs are idempotent), and worker processes are
   recycled. Shutdown is graceful: uvicorn drains requests, then the pool and Redis clients
   close.
6. **Background jobs are monitored.** Beat's 5-minute heartbeat now records when the worker
   ran it; `/healthz/jobs` returns 503 when that is older than 15 minutes. It is for uptime
   monitors, not load-balancer routing.
7. **Production settings guard extended:** `FRONTEND_URL`, `CORS_ORIGINS` and
   `WORKOS_REDIRECT_URI` must be HTTPS, and a wildcard CORS origin is refused in every
   environment. In production `/readyz` hides failure details and logs them.
8. **Frontend:** an error boundary replaces blank screens with a recoverable page, and a code
   chunk missing after a redeploy reloads the page once. Source maps are generated but not
   referenced or served.
9. **Security contact by configuration.** `SECURITY_CONTACT` publishes `/.well-known/security.txt`
   (RFC 9116). No address is invented: `SECURITY.md` says it is not yet confirmed.
10. **Concurrency tests:** two organizations' interleaved requests over a two-connection pool
    never see each other's rows; five simultaneous identical creates make one record and four
    409s.
11. **Operations documentation** in `docs/operations/`: deployment, environment reference,
    migrations, backup and restore, monitoring and troubleshooting, incident response, release
    checklist. Integration evidence is in `docs/integrations/validation.md`.

## Proposed gate

Phase 13 has five separate acceptance states. Each is reported on its own:

| State | Meaning | Status |
|---|---|---|
| Code complete | Production configuration, hardening and docs in the repository | Done (this ADR) |
| Automated tests passed | Every CI job green on `main`, including `prod-smoke` | Passed locally (see README); CI runs on push |
| Real provider validation | Per `docs/integrations/validation.md` | OpenAI and Anthropic connected with $0 spend; non-zero reconciliation and the other six connectors pending |
| External security audit | Pen test on staging under a signed engagement | Not started (needs staging and an engagement) |
| Production deployment | Live on the owner's hosting | Not started (needs the owner's hosting, domain, WorkOS, SMTP) |

The owner approves the first two now; the last three are launch blockers that need the owner's
accounts, and they are listed in `docs/operations/release-checklist.md`.

## Consequences

- A single host is a single point of failure; recovery point up to 24 hours with the bundled
  backups. Moving to managed Postgres with point-in-time recovery is the first scaling step.
- Images must be rebuilt regularly for OS security fixes.
- Master key rotation still means customers reconnect integrations (threat model, risk 8).
