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

## Owner setup (before the first deployment)

Owner decision 2026-12-10: staging runs on **a small VM**; **no domain is registered yet**.
These steps cost money and use the owner's accounts, so the owner does them. Secrets go
straight into `.env.staging` on the server: never into chat, tickets or the repository.

**A. Domain** (about $10–15 a year)

1. Register a domain for Cairn at any registrar (for example Cloudflare Registrar, Porkbun
   or Namecheap). Production will later use the bare domain or `app.`; staging uses
   `staging.<domain>`.
2. If its DNS is on Cloudflare, keep the staging record **DNS only** (grey cloud), so Caddy
   can obtain the certificate itself.

**B. Virtual machine** (about $5–25 a month)

1. Create one VM at any provider (Hetzner, DigitalOcean, AWS Lightsail, …): **Ubuntu 24.04
   LTS, x86-64, 2 vCPU, 4 GB RAM, 40 GB disk or more**, in the region nearest your users. Add
   your SSH public key while creating it; disable password login.
2. In the provider's firewall: allow **22** from your own IP address only, and **80** and
   **443** from anywhere. Nothing else. (Docker-published ports bypass `ufw`, so the
   provider's firewall is the one that counts; only Caddy publishes ports.)
3. On the VM, as root or with sudo:
   ```bash
   apt update && apt -y upgrade && apt -y install git unattended-upgrades
   curl -fsSL https://get.docker.com | sh          # Docker Engine + Compose plugin
   adduser --disabled-password --gecos "" deploy
   usermod -aG docker deploy
   mkdir -p /home/deploy/.ssh && cp ~/.ssh/authorized_keys /home/deploy/.ssh/
   chown -R deploy:deploy /home/deploy/.ssh && chmod 700 /home/deploy/.ssh
   docker version && docker compose version       # Engine 25+ required
   ```
4. Note the VM's public IPv4 (and IPv6, if any).

**C. DNS record**

Add an **A** record `staging` → the VM's IPv4 (and an **AAAA** record → its IPv6, if it has
one). Check from your computer: `nslookup staging.<domain>` returns the VM's address. Do this
before the first start: Caddy needs it to get the certificate.

**D. WorkOS (sign-in)**

1. Sign in at workos.com and open the **Staging** environment (keep **Production** for
   production).
2. *Authentication*: enable AuthKit, and turn on **Magic Auth**: people then sign in and sign
   up with a six-digit code emailed to them (valid 10 minutes, single use). Email + password
   and Google can stay on beside it. Email verification needs no setting: WorkOS always asks a
   new account for an emailed code before it returns to Cairn, and Cairn refuses any account
   WorkOS has not verified.
   WorkOS sends these emails itself, from `workos-mail.com` (subjects start `[STAGING]` outside
   production). To send them from your own domain, add it in the WorkOS dashboard (three CNAME
   records); optional for staging.
3. *Redirects*: add `https://staging.<domain>/api/v1/auth/callback`.
4. Copy the **Client ID** and **API key** directly into `.env.staging` on the VM
   (`WORKOS_CLIENT_ID`, `WORKOS_API_KEY`).

**E. Email (SMTP) for alerts**

Pick one, and put its host, port, user and password into the `SMTP_*` values of
`.env.staging`:

- **A capture sandbox** (for example Mailtrap's sandbox): every alert lands in a test inbox
  and reaches no one. Best for staging.
- **A real provider** (for example Postmark, Amazon SES, Resend) with a verified sending
  domain, if you also want to test delivery. Use a separate sender such as
  `alerts@staging.<domain>`.

**F. Security contact** (optional for staging, required before production)

When you choose the address, set `SECURITY_CONTACT=mailto:<address>` in `.env.staging` and
tell Claude the address so `SECURITY.md` can name it.

Then continue with *First deployment* below, logged in as `deploy`.

## First deployment

On the staging host, as the deploy user, with Docker Engine 25+ and the Compose plugin:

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

Then create an account with **Create an account** (the code arrives by email), sign out,
sign in again with **Sign in with email** and a new code, open the demo workspace, and
trigger one alert to the SMTP sandbox (a budget below the demo's spend does not alert: the demo never sends email; use an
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
