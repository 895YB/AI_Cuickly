# Testing

| Layer | Where | Runs in CI | Command |
|---|---|---|---|
| Backend unit and API tests (real Postgres and Redis) | `backend/tests/` | `backend` | `docker compose exec api pytest` |
| Frontend unit and screen tests (Vitest, Testing Library) | `frontend/src/**/*.test.tsx` | `frontend` | `npm test` |
| End-to-end (Playwright, real browser, whole stack) | `frontend/e2e/` | `e2e` | `npm run test:e2e` |
| Load (k6) | `loadtest/` | `e2e` (3-user smoke) | see [loadtest/README.md](../loadtest/README.md) |
| Security scans | — | `security`, `docker` | see [security/scans.md](security/scans.md) |

## Coverage floors

CI fails if coverage drops below these. Raise them as tests are added; never lower them to
make a change pass.

| | Measured (Phase 12) | Floor | Where |
|---|---|---|---|
| Backend, lines + branches | 93% | 90% | `backend/pyproject.toml` |
| Frontend statements / branches / functions / lines | 75.1 / 64.7 / 65.3 / 76.5% | 74 / 63 / 64 / 75% | `frontend/vite.config.ts` |

```bash
docker compose exec -e COVERAGE_FILE=/tmp/.coverage api pytest --cov --cov-report=term
cd frontend && npm run test:coverage
```

Backend coverage follows async database calls (`concurrency = ["greenlet", "thread"]`);
without that setting it under-reports by about 12 points. The Celery worker entry points are
excluded; the tasks themselves are tested directly.

## End-to-end tests

They run against the stack from `docker compose up` (the web app on `:5173` proxies the
API). Each test signs in as a new, unique user through the development sign-in, so tests
are independent and can run in parallel and repeatedly.

```bash
docker compose up -d
cd frontend
npx playwright install chromium   # once; or E2E_CHANNEL=chrome to use installed Chrome
npm run test:e2e
```

What they cover:

- **smoke:** the homepage (desktop and mobile) claims only live-tested connectors as
  Available and shows no INR; signed-out visitors are sent to sign in.
- **members:** an owner creates an organization and invites a viewer; the viewer accepts
  in a separate browser, opens every page in their navigation without a single request the
  server refuses, and cannot invite or see integrations; the link works once; the owner
  sees the new member.
- **sign-out:** the session ends on the server, not only in the browser.
- **workspace:** every workspace page renders the demo data, labelled DEMO DATA, in USD.
- **directory:** a department, a team and a person are added.

Every test fails on an uncaught page error, a console error, any 5xx response, or a 403
(a 403 means the UI asked for something the user's role does not allow).

`E2E_BASE_URL` points the tests at another address (a staging deployment, once there is
one: Phase 13). They need the development sign-in, so they never run against production.

## Production stack smoke test

`infra/smoke/prod-smoke.sh` builds and starts `docker-compose.prod.yml` with `DOMAIN=localhost`
(Caddy's local certificate authority), throwaway secrets and fake WorkOS credentials, then checks
16 things a production deployment must do: HTTPS and the HTTP redirect, readiness, security
headers, no development sign-in, no API docs, no source maps, `security.txt`, a worker round
trip through the password-protected Redis, and a backup restored into a scratch database with
the same schema revision, policies and API grants. It removes the stack and its volumes
afterwards (`KEEP=1` leaves it running). It needs ports 80 and 443; CI runs it in the
`prod-smoke` job. On Windows run it from Git Bash with `PYTHON=python`.

## Concurrency

`backend/tests/test_concurrency.py` squeezes the database pool to two connections and sends
interleaved requests from two organizations, so pooled connections constantly change tenant;
no response may contain the other organization's rows. It also double-submits a create five
times at once: one record, four 409s, no 500.
