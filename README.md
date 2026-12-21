# Cairn — AI Spend Intelligence

> *Know what every AI dollar buys.* One attributed, explainable USD ledger of spend across AI providers, models, seats and teams.
> "Cairn" is a working codename (see `docs/phase-1/01-product-strategy.md` §9).

**Status:** All 13 phases are approved. Phase 13 (production readiness) approved 2026-12-10: the production configuration, hardening and runbooks are in the repository and pass every automated check, but **Cairn is not deployed anywhere** (neither production, staging nor the public demo in `docs/operations/demo-deployment.md`), the external penetration test has not run, and no connector is validated on a real account yet: all are labelled Beta, including OpenAI and Anthropic, whose real accounts had $0 spend. Pending owner input: the security contact (`SECURITY.md`), the Cursor live test (Phase 11), a GitHub organization with Copilot seats (Phase 6), and the launch items in `docs/operations/release-checklist.md`.

## Build progress

Cairn is built in 13 phases. Each one ends with tests and an approval gate (`docs/phase-1/08-roadmap.md`).

| Phase | Scope | State |
|---|---|---|
| 1. Planning | Strategy, requirements, architecture, data model, API, design, roadmap (`docs/phase-1/`) | ✅ Approved |
| 2. Setup | Monorepo, Docker Compose, Alembic, CI, health checks | ✅ Approved |
| 3. Auth & orgs | Sign-in, organizations, roles, directory, row-level security, audit log | ✅ Approved |
| 4. Design system & dashboard | Tokens, themes, components, chart kit, app shell, ⌘K, Overview on demo data, marketing homepage | ✅ Approved |
| 5. Visibility + ingestion | Credential vault, OpenAI + Anthropic connectors, scheduled syncs, reconciliation, attribution rules, Visibility, Asset Graph, Integration Health | ✅ Approved (real accounts connected and reconciled, but both had $0 spend, so both are labelled Beta until a month of non-zero spend reconciles within ±0.5%) |
| 6. Adoption | GitHub Copilot connector (seats + daily usage reports), active users, idle seats, adoption by department, feature, editor and model adoption, identity links | ✅ Approved (real-account check pending: tested against a GitHub-shaped fake; needs a pilot org with Copilot seats) |
| 7. Cost | Cost explorer and breakdowns, token split, change explanation, month-end forecast with backtest, anomalies, budgets, alerts (in-app + email), CSV export, manual and CSV subscriptions | ✅ Approved |
| 8. ROI | Measured unit costs (per 1M tokens, per seat, per active user), versioned and audited assumptions, estimated value and break-even minutes, always labelled EST | ✅ Approved |
| 9. Control | Budgets, AI app registry (approved / under review / not approved / retired), alert rules (which alerts fire and who is emailed), team leads limited to their teams' spend, role matrix, audit log | ✅ Approved |
| 10. Optimization | Unused seats, duplicate tools, idle keys, cheaper model candidates and budget risk, each with formula, inputs and sources; accept / dismiss / realized (measured); price catalog entered by you; model comparison | ✅ Approved |
| 11. More integrations | Cursor (seats, activity, on-demand spend), Azure OpenAI, AWS Bedrock, Google Vertex AI / Gemini billing, Google Workspace directory; per-provider docs; Available / Beta labels | ✅ Approved (Cursor live test pending; the other four are Beta until a real account is available) |
| 12. Testing & security | Coverage floors in CI, Playwright end-to-end tests, k6 load test and baseline, security review fixes, rate and body limits, hash-pinned dependencies, dependency / secret / SAST / image scans in CI, threat model and pen-test brief | ✅ Approved (security contact pending; external pen test moved to Phase 13) |
| 13. Production readiness | Production stack (`docker-compose.prod.yml`: Caddy HTTPS, read-only non-root containers, password-protected Redis, nightly verified backups with a health check), production smoke test in CI, error handling (409/503/500 with trace ids), pool and statement timeouts, worker time limits and job health, graceful shutdown, error boundary, security.txt, concurrency tests, operations runbooks | ✅ Approved (not deployed; pen test, real-account checks and security contact pending) |

**Phase 13 gate (proposed in ADR 0013, approved):** five separate states, each reported on its own:
code complete (done), automated tests passed (all local runs green, listed below; CI runs on push),
real provider validation (`docs/integrations/validation.md`), external security audit (not started:
needs staging and a signed engagement), production deployment (not started: needs the owner's hosting,
domain, WorkOS and SMTP). Guides: `docs/operations/`.

Phase 13 local results (2026-12-10): backend 323 passed, 0 failed, 0 skipped, coverage 92.95%;
frontend 105 passed, coverage 75.4 / 64.9 / 65.5 / 76.7%; Playwright 8 passed; k6 smoke p95 104 ms,
0% errors; production smoke 16/16; pip-audit, npm audit, gitleaks, Semgrep and Trivy clean.

**Phase 12 gate (proposed in ADR 0012, approved; security contact pending):** CI green on `main` with every job (coverage floors, end-to-end, k6 smoke,
pip-audit, npm audit, gitleaks, Semgrep, Trivy); no open HIGH/CRITICAL finding with a fix available; `docs/security/`
reviewed and the `SECURITY.md` contact supplied; the external penetration test carried into Phase 13 as a launch blocker.
Guides: `docs/testing.md`, `docs/security/`.

**Phase 11 gate (proposed in ADR 0011, approved; Cursor live test pending):** all five connectors on `main` with docs and tests; Cursor connected to a real
team through the Integrations page, its seat count matching the Cursor dashboard and a month's on-demand spend matching the
invoice within 0.5%, then marked *Available*. Azure OpenAI, AWS Bedrock, Google Vertex AI and Google Workspace stay *Beta*
until a real account is available. See `docs/integrations/`.

**Phase 10 gate (proposed in ADR 0010, approved):** every recommendation shows its formula and each input with
its source; actions only record decisions and are audited; realized savings are measured from the data afterwards.
Guide: `docs/optimization.md`. Decisions: `docs/adr/0010-optimization.md`.

**Phase 9 gate (proposed in ADR 0009, approved):** every Control change is role-checked and audited, and a
team lead's spend views contain only their own teams. Guide: `docs/control.md`. Decisions: `docs/adr/0009-control.md`.

**Phase 8 gate:** measured and estimated figures are separated everywhere: separate endpoints and
evidence labels, every estimate input names its source, and tests check that unit metrics carry no
estimate. Guide: `docs/roi.md`. Decisions: `docs/adr/0008-roi-measured-vs-estimated.md`.

**Phase 7 gate:** the change explanation's effects sum exactly to the change (Hypothesis property test, 3,000 cases),
and the forecast backtest is reported in `docs/phase-7/forecast-backtest.md`: month-end error 1.1–1.3% on the demo data,
1.2–7.1% on synthetic series (demo and synthetic data only, labelled as such). Guide: `docs/cost-and-alerts.md`.
Decisions: `docs/adr/0007-cost-budgets-alerts.md`.

**Phase 6 gate (approved; real-account check pending):** a pilot GitHub organization shows real seat activity: seats match GitHub's billing page and idle seats
match GitHub's last-activity dates (`docs/integrations.md` → *Checking adoption*). Decisions:
`docs/adr/0006-adoption-and-copilot.md`.

**Phase 5 gate:** real data must reconcile with provider-reported totals within ±0.5%. Every sync measures this and the
Integrations page shows it; in tests (provider-shaped fakes) the difference is 0.000%. Confirming it on real OpenAI and
Anthropic accounts is the remaining step (`docs/integrations.md`). Decisions and deferrals: `docs/adr/0005-connectors-and-measured-spend.md`.

**Phase 4 gate results:** homepage Lighthouse mobile 98 / 100 / 100 / 100, desktop 100 across the board; mobile LCP 2.2 s
(target 2.0 s) and homepage JS 105.8 KB gzip (target 90 KB) are recorded in `docs/adr/0004-design-system.md`.

## Repository layout

```
backend/            FastAPI API, Celery worker, Alembic migrations (Python 3.11+, 3.12 in Docker/CI)
  app/core/         settings, database, redis, logging, Money (USD-only decimal type)
  app/api/          health endpoints
  app/auth/         sign-in (WorkOS + local dev), sessions
  app/tenancy/      organizations, members, invitations, roles and permissions
  app/directory/    departments, teams, people (CSV import), projects
  app/audit/        append-only audit log
  app/insights/     Overview (demo and measured), inventory, Asset Graph, spend-change decomposition
  app/integrations/ credential vault, OpenAI and Anthropic connectors, sync pipeline, scheduler tasks, attribution
  app/marketing/    "Book a demo" requests
  app/worker/       Celery app (beat schedules provider syncs)
  alembic/          database migrations
  tests/            pytest suite (unit + PostgreSQL integration)
frontend/           React 19 + TypeScript + Vite 7 + Tailwind CSS 4 + React Router + TanStack Query
  src/components/   primitives, states, chips, tabs, popover, date range picker, command palette
  src/charts/       chart kit: stacked columns, waterfall, stat tile, meter, sparkline (each with a table view)
  src/pages/        homepage (pre-rendered), app shell, Overview, Integrations, Visibility, Asset Graph, settings
docs/phase-1/       product strategy, requirements, architecture, data model, API spec, design, roadmap
docs/adr/           architecture decision records (0003: auth and tenancy; 0004: design system; 0005: connectors)
docs/integrations.md  connecting OpenAI and Anthropic, and checking the numbers
docs/testing.md     unit, end-to-end and load tests; coverage floors
docs/security/      threat model, pen-test brief, scans, dependency locks
docs/operations/    deployment, staging, public demo, environment variables, migrations, backup/restore, monitoring, incidents, release checklist
docs/legal/         data handling facts; privacy policy draft; terms and DPA outlines (not reviewed, not published)
loadtest/           k6 load test and baseline
docker-compose.yml  local stack: postgres, redis, migrate, api, worker, beat, web
docker-compose.prod.yml  production stack: caddy (HTTPS), web, api, worker, beat, postgres, redis, backup
infra/              postgres roles, Caddyfile, backup script, production smoke test
  frontend/e2e/     Playwright end-to-end tests
.github/workflows/  CI: backend, frontend, images + Trivy, security scans, end-to-end + k6 smoke
```

## Quick start with Docker (recommended)

Requires Docker Desktop.

```bash
cp .env.example .env          # then change POSTGRES_PASSWORD and set CREDENTIALS_MASTER_KEY (below)
docker compose up --build
```

`CREDENTIALS_MASTER_KEY` encrypts provider keys. Generate one per environment and keep it out of git:

```bash
python -c "import base64, os; print(base64.b64encode(os.urandom(32)).decode())"
```

Without it the app runs, but connecting a provider returns 503. Losing it makes stored provider keys unreadable
(reconnect them); it is required in staging and production.

| URL | What |
|---|---|
| http://localhost:5173 | Web app (Vite dev server) |
| http://localhost:5173/status | System status page (calls the API through the dev proxy) |
| http://localhost:5173/design | Component gallery (both themes; not indexed) |
| http://localhost:8000/healthz | Liveness |
| http://localhost:8000/readyz | Readiness: Postgres, migrations, Redis |
| http://localhost:8000/healthz/jobs | Background jobs: last worker heartbeat (turns ok about 5 minutes after start) |
| http://localhost:8000/api/docs | Interactive API docs (disabled in production) |

Run the backend checks inside the container (Linux, Python 3.12, real Postgres and Redis):

```bash
docker compose exec api sh -c "ruff check --no-cache . && python -m mypy --cache-dir=/tmp/mypy app && python -m pytest -p no:cacheprovider"
```

Integration tests use a **separate `cairn_test` database**, because they migrate it down to an empty schema.
`infra/postgres/01-init.sh` creates it when the Postgres volume is first initialized.
On Windows, `docker` lives in `C:\Program Files\Docker\Docker\resources\bin` (a new terminal picks it up on PATH).

## Signing in

Local development uses `AUTH_PROVIDER=dev`: open http://localhost:5173/login and enter any email (no password).
The server refuses this mode in staging and production.

**To use real sign-in (WorkOS):**
1. Create a WorkOS account and open the **Staging** environment.
2. Under *Authentication*, enable AuthKit and **Magic Auth** (a six-digit code emailed at sign-in
   and sign-up; WorkOS sends it). New accounts always confirm their email with a code.
3. Under *Redirects*, add `http://localhost:5173/api/v1/auth/callback`.
4. Copy the **Client ID** and **API key** into `.env`:
   ```
   AUTH_PROVIDER=workos
   WORKOS_CLIENT_ID=client_...
   WORKOS_API_KEY=sk_test_...
   ```
5. `docker compose up -d api` and sign in at http://localhost:5173/login.

## Demo workspace

A new organization has no data, and Cairn never invents numbers for it: the Overview says so and offers the
**demo workspace**. That is a separate organization (`is_demo`), created per user by `POST /api/v1/orgs/demo`, whose
figures come from a deterministic generator (`backend/app/insights/demo_data.py`). Every demo figure carries a
`DEMO` chip, and the app shows a striped *Demo data* banner.

## Integrations

Owners and admins connect **OpenAI** and **Anthropic** with an Admin key, and **GitHub Copilot** with a GitHub
organization and a `read:org` token from an organization owner, on the Integrations page (finance can view; other
roles cannot). The key is validated with the provider, encrypted with a per-organization data key, and never shown
again. The worker syncs each integration about hourly (`cairn.sync_due` every 15 minutes picks the due ones) and
re-reads the last 3 days; **Sync now** queues one immediately. Each sync records whether Cairn's total matches the
provider's within ±0.5%. Map provider projects, workspaces and keys to Cairn projects under *Attribution*.
The Overview, Visibility and Asset Graph then show measured spend; **Adoption** shows Copilot seats, daily active users,
idle seats (30+ days) with their evidence, and adoption by department, feature, editor and model. Copilot is billed per
seat and GitHub reports no seat price, so it is not counted as spend. See `docs/integrations.md`.

Amounts are USD only: rows reported in another currency are left out and counted, never converted.

## Optimization

**Optimization** (`/app/optimization`) lists recommendations from fixed rules: unused seats, duplicate tools, idle
API keys (hygiene), cheaper model candidates and budget risk. Each shows its formula and every input with its source;
estimates carry the EST chip and the headline counts only high and medium confidence. Owners, admins and finance
accept, dismiss (with a reason) or mark them realized, which Cairn then measures from the data. Cairn ships no model
prices: you enter them with their source and date in the price catalog. The model comparison sets your measured cost
per 1M tokens beside those prices. Cairn never changes anything at a provider. See `docs/optimization.md`.

## Control

**Control** (`/app/control`) brings together budgets, the AI app registry (each app's status, linked to the
integrations and subscriptions that show it in use, plus what is in your data but not yet registered), alert rules
(which alerts fire and which roles are emailed, including spend on apps that are not approved and failing
integrations), access (the role matrix and the teams each team lead sees) and the audit log. Team leads see spend
only for their own teams. Cairn records decisions and alerts; it never blocks or changes anything at a provider.
See `docs/control.md`.

## ROI

**ROI** (`/app/roi`) shows measured unit costs (cost per 1M tokens, cost per seat and per active user)
and, in a separate panel marked EST, the estimated value of time saved from assumptions you enter
(minutes saved per active day and loaded hourly cost), with break-even minutes. Cairn never supplies
default assumptions; each change is a new, audited version. See `docs/roi.md`.

## Cost, budgets and alerts

**Cost** (`/app/cost`) has three tabs (budgets moved to Control in Phase 9). *Explorer* shows spend by provider, model, department, team, project, API key,
token type or tool, with the token split, why spend changed (volume, mix, price, new, stopped and seat effects that
add up exactly), and a month-end forecast with its range and typical error. *Subscriptions* (entered by
hand or imported from CSV, spread evenly over each billing period) and *Anomalies* (with acknowledge and dismiss)
complete it. The Overview uses the same numbers. After each sync, crossed budget thresholds, forecasts over budget
and new anomalies raise an alert under the header bell, emailed to the roles chosen in Control's alert rules. In development the
emails land in Mailpit at http://localhost:8025 (see `.env.example`). Owners, admins and finance manage budgets,
subscriptions and thresholds; exports are audited. See `docs/cost-and-alerts.md`.

## Production deployment

`docker-compose.prod.yml` runs Cairn on one Linux host behind Caddy, which obtains the HTTPS
certificate for your domain. Copy `.env.production.example` to `.env.production`, fill it in,
then:

```bash
docker compose --env-file .env.production -f docker-compose.prod.yml up -d --build
```

Staging uses the same file with `.env.staging` on its own host ([staging](docs/operations/staging.md)).
A public demo with one-click guest access (sample data only) is configured for Vercel + Render in
`frontend/vercel.json` and `render.yaml` ([demo deployment](docs/operations/demo-deployment.md));
`infra/smoke/demo-smoke.sh` rehearses it locally.
The API refuses to start with unsafe production settings. `infra/smoke/prod-smoke.sh` runs the
whole production stack locally with throwaway settings and checks it (CI runs it too). Guides:
[deployment](docs/operations/deployment.md), [environment variables](docs/operations/environment.md),
[migrations](docs/operations/migrations.md), [backup and restore](docs/operations/backup-restore.md),
[monitoring](docs/operations/monitoring.md), [incident response](docs/operations/incident-response.md),
[release checklist](docs/operations/release-checklist.md), [integration validation](docs/integrations/validation.md).

Health: `/healthz` (liveness), `/readyz` (database, migrations, Redis), `/healthz/jobs` (worker and
beat heartbeat).

Data retention and deletion: a nightly job deletes raw provider records past each
organization's retention (395 days by default), sessions 30 days after they end, and demo
requests after `DEMO_REQUEST_RETENTION_DAYS`. Owners delete a whole organization in Settings →
Organization; anyone deletes their own account in Settings → Your account
([data handling](docs/legal/data-handling.md)).

## Homepage and production build

`npm run build` type-checks, builds the client, builds a server bundle, and pre-renders the homepage into
`dist/index.html` (`scripts/prerender.mjs`); every other route is served `dist/app.html`. Set `SITE_URL`
(e.g. `SITE_URL=https://cairn.example npm run build`, or `--build-arg SITE_URL=…` for the Docker image) to add the
canonical URL, `og:url` and `sitemap.xml`. The production image (`docker build --target prod`) serves on port 8080.

## Database roles

The API connects as `cairn_api`, a least-privilege role that PostgreSQL row-level security applies to. Migrations run
as the owner (`MIGRATION_DATABASE_URL`). `infra/postgres/01-init.sh` creates the roles for new Docker volumes. See
`docs/adr/0003-auth-and-tenancy.md`.

## Running without Docker

You need PostgreSQL 16 and Redis 7 reachable from your machine. Set `DATABASE_URL` and `REDIS_URL` in `.env`, using `localhost` instead of the service names.

**Backend**
```bash
cd backend
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"      # macOS/Linux: .venv/bin/python (Docker and CI use the hashed locks)
.venv/Scripts/python -m alembic upgrade head
.venv/Scripts/python -m uvicorn app.main:app --reload
.venv/Scripts/python -m celery -A app.worker.celery_app worker --pool=solo --loglevel=INFO   # --pool=solo on Windows
```

**Frontend**
```bash
cd frontend
npm install
npm run dev          # http://localhost:5173; proxies /api, /healthz, /readyz to :8000
```

## Quality checks

| | Command (run inside `backend/` or `frontend/`) |
|---|---|
| Backend lint / format / types | `ruff check .` · `ruff format --check .` · `python -m mypy app` |
| Backend tests | `python -m pytest` (add `TEST_DATABASE_URL=postgresql+asyncpg://…` to run the PostgreSQL integration tests) |
| Frontend | `npm run lint` · `npm run typecheck` · `npm run format:check` · `npm test` · `npm run build` · `npm run check:currency` |
| Coverage | backend `pytest --cov` (floor 90%) · frontend `npm run test:coverage` (floors in `vite.config.ts`) |
| End-to-end | `npm run test:e2e` with the stack running (see `docs/testing.md`) |
| Load | `loadtest/README.md` |
| Security scans | `docs/security/scans.md` |

CI runs all of these, plus a migration drift check and round trip, a live `/readyz` smoke test and a Celery round trip against real Postgres and Redis, Docker image builds with a Trivy scan, dependency / secret / static-analysis scans, the end-to-end tests and a k6 smoke run against the whole stack, and the production stack smoke test (`infra/smoke/prod-smoke.sh`). Report vulnerabilities as described in `SECURITY.md`.

## Engineering rules (abridged)

- **USD only.** Money is a `Decimal` with `currency="USD"` (`backend/app/core/money.py`). It is serialized as a string. Floats are rejected. The frontend build fails if `₹` or `"INR"` appears (`npm run check:currency`).
- **No secrets in code.** Configuration comes from environment variables (`.env.example` lists them). `.env` is git-ignored.
- **Phase-gated delivery.** Each phase ends with tests and an approval gate (`docs/phase-1/08-roadmap.md`).

## Troubleshooting: Windows Smart App Control

On Windows with **Smart App Control** enforced, unsigned native binaries in `node_modules` and `.venv` can fail with
*"An Application Control policy has blocked this file."* This repository is set up to work around that:

- **Frontend:** Rollup is replaced by its official WebAssembly build (`overrides` in `frontend/package.json`). See `docs/adr/0002`.
- **Backend:** SQLAlchemy's optional C extensions may be blocked. Reinstall without them:
  `DISABLE_SQLALCHEMY_CEXT=1 python -m pip install --force-reinstall --no-deps --no-binary sqlalchemy "sqlalchemy[asyncio]"`
- **mypy:** run it as `python -m mypy`, not `mypy.exe`.
- Docker Desktop avoids all of this, because everything runs in Linux containers.
