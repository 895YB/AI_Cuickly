# Staging

Staging is production's twin: the same `docker-compose.prod.yml`, images built from the same
commit, HTTPS through Caddy, WorkOS sign-in, real SMTP, nightly backups. Only the host, the
domain, the accounts and the secrets differ. Every release goes to staging first. The external
penetration test and the real-account connector checks ([validation.md](../integrations/validation.md))
run against staging, never against production.

**Status:** configuration ready and checked in CI (the staging config must render with
`APP_ENV=staging` on every service). Nothing is deployed: a host, a domain and the accounts
below are owner decisions.

## Rules

- **Its own host.** Caddy binds ports 80 and 443, so staging cannot share a host with
  production. A 2 vCPU / 4 GB VM is enough ([host requirements](deployment.md#host-requirements)).
- **Its own secrets.** Generate every secret again; never copy one from `.env.production`.
  A leaked staging secret must not open production.
- **Its own accounts.** A separate WorkOS *staging* environment, and an SMTP sandbox or a
  separate sending domain, so test alerts never reach customers.
- **No production data.** Never restore a production backup into staging. Use the demo
  workspace, or provider accounts the owner has authorized for testing.

## First deployment

On the staging host, as the deploy user, with Docker Engine 24+ and the Compose plugin:

```bash
# 1. DNS: an A/AAAA record for staging.<your-domain> pointing at this host (owner).
# 2. Code at the commit or tag being tested.
git clone https://github.com/895YB/AI_Cuickly.git cairn && cd cairn
git checkout <tag-or-commit>

# 3. Settings: fill in every "replace-me" (docs/operations/environment.md).
cp .env.staging.example .env.staging && chmod 600 .env.staging
python3 -c "import secrets; print(secrets.token_urlsafe(48))"                  # SESSION_SECRET
python3 -c "import base64,os; print(base64.b64encode(os.urandom(32)).decode())" # CREDENTIALS_MASTER_KEY
python3 -c "import secrets; print(secrets.token_urlsafe(32))"                  # each password

# 4. Check, then start (one --env-file flag: .env.staging names itself in CAIRN_ENV_FILE).
docker compose -p cairn-staging --env-file .env.staging -f docker-compose.prod.yml config --quiet
docker compose -p cairn-staging --env-file .env.staging -f docker-compose.prod.yml up -d --build

# 5. Verify.
docker compose -p cairn-staging --env-file .env.staging -f docker-compose.prod.yml ps
curl -fsS https://staging.<your-domain>/readyz        # {"status":"ready"}
curl -fsS https://staging.<your-domain>/healthz/jobs  # "ok" within ~5 minutes
curl -fsS https://staging.<your-domain>/.well-known/security.txt   # once SECURITY_CONTACT is set
```

Then sign in through WorkOS, open the demo workspace, and trigger one alert to the SMTP
sandbox (a budget below the demo's spend does not alert: the demo never sends email; use an
organization with a connected test account).

`infra/smoke/prod-smoke.sh` runs the same stack with throwaway settings and checks HTTPS,
security headers, the disabled development sign-in, the worker and a backup restore. Run it on
a scratch machine (it uses ports 80/443), not on the staging host while staging is running.

## Releasing to staging

```bash
cd cairn && git fetch --tags && git checkout <new-tag>
# set CAIRN_VERSION=<new-tag> in .env.staging
docker compose -p cairn-staging --env-file .env.staging -f docker-compose.prod.yml \
  exec backup /bin/sh /backup/backup.sh once          # backup before migrating
docker compose -p cairn-staging --env-file .env.staging -f docker-compose.prod.yml up -d --build
```

Then run the post-release checks from the [release checklist](release-checklist.md#every-release).
Rollback is the same as production (the **Rollback** paragraph in
[deployment.md](deployment.md#releasing-a-new-version)).

## Promoting to production

A release is promoted only after, on staging: CI green on the exact commit, the deployment
above succeeded, the post-release checks passed, and nothing new appeared in the logs for a
day. Production is then deployed from the **same tag** with `.env.production`.
