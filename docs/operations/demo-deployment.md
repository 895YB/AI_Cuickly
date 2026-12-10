# Public demo deployment (Vercel + Render)

A public, interactive demo for prospective customers. A visitor clicks **Explore the live
demo**, with no sign-up. They get a private, temporary workspace filled with invented sample
data, labelled DEMO, in US dollars. It is **not** the SaaS: production and staging use
`docker-compose.prod.yml` ([deployment](deployment.md), [staging](staging.md)).

**Status:** configuration ready and checked locally and in CI. **Nothing is deployed.** Creating
the Render and Vercel resources costs money, so the owner does it with this runbook.

Decision record: [ADR 0015](../adr/0015-public-demo.md).

## How it fits together

```
browser ──HTTPS──▶ Vercel  (frontend/dist: homepage, app shell, assets)
                     │  rewrites /api/*, /healthz, /readyz, /.well-known/security.txt
                     ▼
                   Render web service  cairn-demo-api      (FastAPI, uvicorn; migrations pre-deploy)
                   Render worker       cairn-demo-worker   (Celery worker)
                   Render worker       cairn-demo-beat     (Celery beat: exactly one)
                   Render Postgres 16  cairn-demo-db       (private network only)
                   Render Key Value    cairn-demo-redis    (private network only; noeviction)
```

**Why Vercel proxies the API instead of the browser calling Render.** The session is an
HttpOnly cookie, and the API accepts writes only from its own Origin. Through the rewrite,
every API call is same-origin (`*.vercel.app` or your domain). The cookie is first-party,
the Origin check holds, and the CSP keeps `connect-src 'self'`. If the browser called
`*.onrender.com` directly, the cookie would be a third-party cookie, which Safari and Firefox
block. So **`VITE_API_BASE_URL` stays empty**. (The app's variable is `VITE_API_BASE_URL`; there
is no `VITE_API_URL`.) Never put a secret in any `VITE_*` variable: it is shipped to browsers.

**What keeps the demo safe** (each is tested; see *Verification* below):

- `APP_ENV=demo` allows only `AUTH_PROVIDER=guest`. Development login and WorkOS are refused,
  and guest access is refused in staging and production.
- Every organization on this deployment is a demo workspace: creating a real one returns 403.
  Customer data cannot land here.
- Demo workspaces cannot connect providers (400), so no provider keys are ever stored. The
  credential vault key is not needed.
- Each guest sees only their own workspace. Row-level security is unchanged, and the API
  connects as the least-privilege role `cairn_api`, not as the database owner.
- Guests, their sessions and their workspaces are deleted after `DEMO_GUEST_TTL_HOURS`
  (default 4) by the hourly `cairn.purge_guests` job. Nothing a visitor does outlives that.
- Abuse limits:
  - New guests: 10 per IP address per hour, and 300 per hour in total.
  - The API: 300 requests per minute per guest session.
  - Request bodies are capped, and the demo's own budgets and apps are read-only.
  - The total cap does not depend on the client address. Someone who calls the Render URL
    directly can forge `X-Forwarded-For` and dodge the per-address limit, but not the total cap.
- Interactive API docs are off, and `/readyz` hides failure details, as in production. Cairn
  has no admin endpoints.

**The sample data.** It is generated per request for any demo organization, so there is
nothing to seed, and every guest sees the full set:

- 90 days of spend across providers, and cost trends
- forecast and anomalies
- budgets, with alerts against them
- the AI application registry
- team leads and adoption
- ROI estimates and optimization opportunities
- the asset graph

What guests create themselves, such as a budget of their own, lives in their own workspace
until the purge.

## Cost (USD per month, estimate; check render.com/pricing and vercel.com/pricing)

| Item | Plan in `render.yaml` / Vercel | Approx. |
|---|---|---|
| API web service | `0.5c-512mb` | $7 |
| Celery worker | `0.5c-512mb` | $7 |
| Celery beat | `0.5c-512mb` | $7 |
| Postgres 16 | `0.1c-256mb` | $6 |
| Key Value | `256mb` | $10 |
| Render workspace | Hobby | $0 |
| Vercel | **Pro**: Hobby is for non-commercial use only, and this demo is shown to customers | $20 per member |
| **Total** | | **about $57** plus bandwidth overage |

Cheaper, at a cost:
- Key Value `free` (25 MB, no persistence) saves $10. Queued jobs can be lost on restart, which
  is tolerable for a demo.
- Running beat inside the worker (`celery … worker -B`, one worker instance only) saves $7 but
  departs from the architecture.

Free web services sleep when idle, and background workers have no free plan. A custom domain
(about $10–15 a year) is optional.

## Environment variables (names only)

Set in `render.yaml`: `APP_ENV=demo`, `AUTH_PROVIDER=guest`, `COOKIE_SECURE`, `LOG_JSON`,
`DEMO_GUEST_TTL_HOURS`, `DEMO_GUEST_LIMIT_PER_IP_PER_HOUR`, `DEMO_GUEST_LIMIT_PER_HOUR`,
`API_RATE_LIMIT_PER_MINUTE`, `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `PORT`, `WEB_CONCURRENCY`,
`FORWARDED_ALLOW_IPS`.

Generated or linked by Render: `SESSION_SECRET` (generated), `MIGRATION_DATABASE_URL` (the
database owner, API service only), `REDIS_URL`.

You enter these in the Render Dashboard, on the API, the worker and beat:

| Variable | Value |
|---|---|
| `FRONTEND_URL` | the demo's public URL, e.g. `https://cairn-demo.vercel.app` (no trailing slash) |
| `CORS_ORIGINS` | the same URL |
| `DATABASE_URL` | printed by step 3 below: the `cairn_api` login, never the owner |

Optional: `SECURITY_CONTACT` (`mailto:` or `https:`), once you have chosen one.

Vercel needs **no** environment variables.

Not used by the demo: `WORKOS_*`, `CREDENTIALS_MASTER_KEY`, `SMTP_*`, `AWS_*`.

## Deployment sequence

1. **Choose the demo URL first.** The Vercel project name sets it: project `cairn-demo` gives
   `https://cairn-demo.vercel.app`. The API checks the Origin against this URL.

2. **Render: apply the Blueprint.** In the Render Dashboard choose **New → Blueprint**, connect
   the GitHub repository and pick the branch. Render reads `render.yaml` and shows five
   resources; check that the plans are the ones you want to pay for. When it asks for the
   `sync: false` values, enter:
   - `FRONTEND_URL` and `CORS_ORIGINS`: the URL from step 1, on all three services.
   - `DATABASE_URL`: the temporary placeholder `postgresql://pending:pending@localhost/pending`
     on all three services. Step 3 replaces it.

   Apply. Render creates the database and Key Value, builds the image three times, and runs
   `alembic upgrade head` as the database owner before starting the API. The API's `/healthz`
   is up, but `/readyz` fails until step 3, because the placeholder login does not exist.

   If the service name `cairn-demo-api` was taken and Render gave the API another hostname,
   replace `cairn-demo-api.onrender.com` in `frontend/vercel.json` with the real one. The
   config test in `backend/tests/test_demo_deploy_config.py` then needs the same change.

3. **Create the API's database login.** Open the Render Dashboard → `cairn-demo-api` →
   **Shell**, and run:
   ```bash
   python -m app.ops.create_app_role
   ```
   It connects as the owner and creates `cairn_api`. It is a member of `cairn_app`, has no
   superuser, BYPASSRLS, CREATEROLE or CREATEDB rights, and has a new random password. It then
   prints the `DATABASE_URL` once. Copy that URL into `DATABASE_URL` on the API, the worker and
   beat (Render → service → Environment), then clear the shell. Running the tool again only
   rotates the password, so you would update all three services again.

   If it reports *no CREATEROLE*, the database user cannot create roles. Ask Render support,
   or stop here. **Never** run the API as the owner, because the owner can read across
   organizations.

4. **Redeploy** the API, then the worker and beat (Manual Deploy → Deploy latest commit).
   Then check:
   ```bash
   curl -fsS https://cairn-demo-api.onrender.com/readyz
   curl -fsS https://cairn-demo-api.onrender.com/healthz/jobs
   ```
   - `/readyz` should report database ok, Redis ok, migrations at head.
   - `/healthz/jobs` turns 200 within about 5 minutes, once beat's heartbeat has run on the worker.

5. **Vercel: import the project.** In Vercel choose **Add New → Project**, import the GitHub
   repository, and set:
   - **Root Directory:** `frontend`
   - **Framework Preset:** Vite. `frontend/vercel.json` also sets install `npm ci`, build
     `npm run build && npm run check:currency && find dist -name '*.map' -delete`, and output
     `dist`.
   - **Node.js:** 22.x (Project Settings → General)
   - **Environment variables:** none
   - **Project name:** the one from step 1

   Deploy. `vercel.json` also:
   - proxies `/api/*`, `/healthz`, `/readyz` and `/.well-known/security.txt` to Render;
   - serves the pre-rendered homepage at `/` and the app shell (`app.html`) for every client
     route, so direct links and refreshes work;
   - leaves assets and files alone;
   - sends the same security headers as the nginx image: CSP, X-Frame-Options DENY, nosniff,
     Referrer-Policy, Permissions-Policy and HSTS.

6. **Verify from outside.** These checks are described under *Verification* below.
   ```bash
   infra/smoke/demo-check.sh https://cairn-demo.vercel.app
   cd frontend && E2E_DEMO=1 E2E_BASE_URL=https://cairn-demo.vercel.app npx playwright test e2e/demo.spec.ts --project=chromium
   ```
   Then open the URL in a private window and click **Explore the live demo**.

**Updates.** `autoDeployTrigger` is off, so nothing deploys on push. To release:
1. Deploy the API first. Its pre-deploy step runs the migrations.
2. Then deploy the worker and beat.
3. Then let Vercel build the same commit (Vercel deploys on push by default; turn that off
   under Git settings if you want the same manual control).
4. Run `demo-check.sh` again.

## Rollback

- **Frontend:** Vercel → Deployments → the previous deployment → **Instant Rollback**
  (or Promote to Production).
- **Backend:** Render → each service → Events → the previous deploy → **Rollback**. Do the API
  first.
- **Migrations:** they only move forward on deploy. If a release added a migration, the old
  code usually still runs, because migrations are additive (see [migrations](migrations.md)).
- **Starting over:** the demo's data is disposable. The cleanest full reset is to delete
  `cairn-demo-db` and Key Value and apply the Blueprint again, from step 2. Never restore a
  production backup into the demo.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| API deploy fails in pre-deploy: `permission denied to create role` | The owner has no CREATEROLE | See step 3; contact Render support |
| `/readyz`: database `error: InvalidPasswordError` or `InvalidAuthorizationSpecificationError` | `DATABASE_URL` is still the placeholder, or differs between services | Step 3 again; paste the printed URL on all three; redeploy |
| `/readyz`: `migrations pending` | Pre-deploy did not run, or was skipped | Render Shell on the API: `alembic upgrade head` |
| Clicking the demo button gives 403 | `FRONTEND_URL` or `CORS_ORIGINS` is not exactly the URL in the address bar (scheme, host, no trailing slash) | Fix both on the API; redeploy |
| A custom domain gives 403 | Same: the Origin is now your domain | Set both variables to the new domain (comma-separate in `CORS_ORIGINS` to keep both) |
| "Too many attempts" | 10 guests per hour from one address (offices behind one NAT share it) | Raise `DEMO_GUEST_LIMIT_PER_IP_PER_HOUR` on the API |
| "The demo is busy" | 300 guests per hour in total | Check the logs for abuse (`guest.created`); raise `DEMO_GUEST_LIMIT_PER_HOUR` if it is real traffic |
| Signed out after a few hours | By design: guests last `DEMO_GUEST_TTL_HOURS` | Click Explore again |
| API calls return Vercel's 404 page | The `vercel.json` rewrite points at the wrong Render hostname | Step 2's hostname note |
| A direct link or refresh shows 404 | The Root Directory is not `frontend`, so `vercel.json` is ignored | Fix the Vercel project setting; redeploy |
| `/healthz/jobs` stays 503 | Beat or the worker is not running, or has a different `REDIS_URL` | Check both services' logs; there must be exactly one beat |
| `Too many connections` | The pools are larger than the database allows | Keep `DB_POOL_SIZE` 3 / `DB_MAX_OVERFLOW` 2, or a larger database plan |

## Verification

**Done locally** on the same images, migrations and database roles, behind a same-origin
HTTPS proxy (Caddy instead of Vercel):

- `infra/smoke/demo-smoke.sh` starts the stack as `APP_ENV=demo` and runs `demo-check.sh`
  (28 checks), plus a worker round trip and the guest purge under the real roles.
- `e2e/demo.spec.ts` runs the browser journeys against it:
  - explore without sign-up
  - DEMO labels and USD
  - direct links and reloads
  - budget create, edit and delete
  - CSV export
  - two visitors isolated from each other
- `backend/tests/test_guest.py`, `test_create_app_role.py` and `test_demo_deploy_config.py`
  cover the configuration rules, guest isolation, limits, the purge, the role tool, and the
  consistency of `render.yaml` and `vercel.json`.
- CI runs the smoke and the tests.

**Not verified until the owner deploys:**
- Render's and Vercel's own behaviour:
  - that Blueprint plan names and `fromService … connectionString` for Key Value are accepted
    as written;
  - whether Render's default database user can create roles;
  - the Vercel rewrite and headers in their environment.
- The `vercel.json` routing patterns were checked with regular expressions locally, not on Vercel.
