# Threat model

Reviewed in Phase 12 (2026-12-10). Update it when a feature adds data, a route or a
provider.

## What we protect

| Asset | Why it matters |
|---|---|
| Provider credentials (admin API keys, client secrets, role ARNs, service account keys) | Read access to a customer's billing and usage at the provider |
| Customer spend, usage and directory data | Confidential business information; people's names and emails |
| Sessions | A stolen session is the user's access |
| Tenant boundaries | One organization must never see another's data |
| The audit log | Evidence of who changed what |

## Who might attack

- Someone on the internet with no account.
- A signed-in user of another organization (the main multi-tenant risk).
- A member with a low role (viewer, team lead) trying to read or change more.
- A compromised or malicious dependency.
- A provider API that returns unexpected or hostile data.

## Trust boundaries

1. Browser → web app (nginx, static files) and API (`/api/v1`).
2. API → Postgres (row-level security as the last line), Redis (rate limits, locks, queue).
3. Worker → provider APIs (outbound only, with the customer's credential).
4. Sign-in: WorkOS (production) → API callback. With Magic Auth, WorkOS emails a six-digit
   code (10 minutes, single use) and checks it; Cairn stores no codes, and the callback
   refuses any account whose email is not verified.

## Threats and mitigations

| Threat | Mitigation | Verified by |
|---|---|---|
| Reading another organization's data by changing `X-Org-Id` or an ID in a URL | Membership checked on every request; forced RLS on every tenant table; the API role cannot bypass RLS | `test_tenant_isolation.py`, `test_hardening.py` (RLS on every table) |
| A low role reading or changing too much | Permission per route on the server; the UI hides what a role cannot use and never requests it | `test_orgs_members.py`, `e2e/members.spec.ts` (viewer walks every page, no 403s) |
| Calling the API without signing in | Every route requires a session unless on a reviewed public list | `test_every_other_route_requires_sign_in` |
| Cross-site request forgery | `SameSite=Lax` cookie plus an `Origin` allow-list on state-changing requests | `test_auth_flow.py` (`test_cross_site_writes_are_blocked`) |
| Credential theft from the database or logs | AES-256-GCM envelope encryption bound to org and integration; secrets scrubbed from provider error messages; never returned by the API | `test_security_units.py`, `test_integrations.py`, `test_hardening_units.py` |
| Credential exfiltration through provider-supplied URLs (SSRF) | Next-page links followed only on the provider's own host (Azure, Copilot report downloads never get the GitHub token); BigQuery job IDs validated before use | `test_more_integrations.py`, `test_adoption.py` (`test_reports_are_downloaded_without_the_token`) |
| Brute force and request floods | Per-IP limits on sign-in, per-session API limit, body size cap | `test_hardening.py` |
| Sensitive data cached by browsers or proxies | `Cache-Control: no-store` on all API responses | `test_api_responses_are_not_cacheable` |
| Cross-site scripting | React escaping, no `dangerouslySetInnerHTML`, strict CSP (`script-src 'self'`) | Semgrep (`p/react`) |
| Vulnerable or tampered dependencies | Hash-pinned lock, `pip-audit`, `npm audit`, Trivy image scan in CI | CI `security` and `docker` jobs |
| Leaked secrets in the repository | gitleaks over the full history in CI | CI `security` job |
| Development sign-in in production | Configuration refuses `AUTH_PROVIDER=dev` outside local and test; the route returns 404 there | `test_config.py`, `test_auth_flow.py` |

## Risks that remain (known, not yet fixed)

1. **Proxy IP addresses.** *Addressed in Phase 13 for the bundled configuration:* Caddy
   replaces any client-sent `X-Forwarded-For`, and the API trusts forwarded headers only
   because nothing but Caddy can reach it (`docker-compose.prod.yml`). Any other hosting must
   do the equivalent (`docs/operations/deployment.md`); otherwise per-IP limits apply to
   everyone together.
2. **Public health and metadata.** `/readyz`, `/healthz/jobs`, `/api/v1/meta` and
   `/api/v1/roles` are public and return no customer data. *Phase 13:* in production
   `/readyz` no longer returns failure details (migration revisions, exception names); they
   are logged instead.
3. **Redis authentication.** *Addressed in Phase 13:* the production Redis requires a
   password and is reachable only on the internal network. Local compose still has none (it
   binds to 127.0.0.1). A managed Redis should also use TLS (`rediss://`).
4. **Unfixed operating-system CVEs in the API base image** (Debian has no fix yet). They
   are listed by the CI scan and picked up by rebuilding when fixes ship. See
   [scans.md](scans.md).
5. **Rate limits fail open.** If Redis is down, limits are not enforced (the API keeps
   working). This is deliberate; Redis health is monitored through `/readyz`.
6. **No multi-factor authentication of our own.** Sign-in is delegated to WorkOS, so MFA
   and SSO policies are the customer's identity provider's. An account that signs in with an
   emailed code (Magic Auth) is only as safe as its mailbox.
7. **Beta connectors** (all of them for now: OpenAI and Anthropic were connected to real
   accounts with $0 spend; GitHub Copilot, Cursor, Azure OpenAI, AWS Bedrock and Google have not
   been tested against real accounts at all); their handling of unexpected responses is tested only against
   fakes.
8. **Master key rotation.** There is no in-place re-encryption of stored provider
   credentials under a new `CREDENTIALS_MASTER_KEY`; rotating it means customers reconnect
   their integrations (`docs/operations/incident-response.md`). A KMS-backed key with
   rotation is future work.
9. **No external penetration test yet.** It needs a staging deployment and a signed
   engagement (`pentest.md`). It is a launch blocker.
10. **Deleting an organization deletes its audit log.** Customer data deletion is complete by
    design (Settings → Organization, owners only, name typed back; `DELETE /api/v1/orgs/current`),
    so the organization's audit rows go with it. The deletion itself is recorded only as the
    structured log line `org.deleted` (organization and user IDs). Keep application logs in a
    log service if you need that record beyond the host's log rotation. Backups still hold the
    data until they expire (`BACKUP_RETENTION_DAYS`).
11. **The public demo has an unauthenticated sign-in** (`APP_ENV=demo`, ADR 0015). Anyone can
    create a temporary guest with its own demo workspace. This is bounded in four ways:
    - demo data only, and no real organizations or provider connections;
    - row-level security, as everywhere else;
    - deletion after `DEMO_GUEST_TTL_HOURS`;
    - limits of 10 new guests per address and 300 in total per hour.

    The Render API hostname is reachable directly, bypassing Vercel, so the per-address limit
    can be dodged with a forged `X-Forwarded-For`; the total cap cannot. The demo is a separate
    deployment with its own database and secrets. Guest access is refused by configuration in
    staging and production.
