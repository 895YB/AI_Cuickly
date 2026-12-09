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
4. Sign-in: WorkOS (production) → API callback.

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

1. **Proxy IP addresses.** Behind a load balancer the API sees the proxy's address, so
   per-IP limits apply to everyone together unless `FORWARDED_ALLOW_IPS` is set. Phase 13
   must set it for the chosen hosting.
2. **Public health and metadata.** `/readyz` reports whether Postgres and Redis respond,
   and `/api/v1/meta` and `/api/v1/roles` are public. None returns customer data; Phase 13
   can restrict `/readyz` to the internal network.
3. **Redis without authentication in local compose.** It is bound to 127.0.0.1 there.
   Production must use a managed Redis with authentication and TLS.
4. **Unfixed operating-system CVEs in the API base image** (Debian has no fix yet). They
   are listed by the CI scan and picked up by rebuilding when fixes ship. See
   [scans.md](scans.md).
5. **Rate limits fail open.** If Redis is down, limits are not enforced (the API keeps
   working). This is deliberate; Redis health is monitored through `/readyz`.
6. **No multi-factor authentication of our own.** Sign-in is delegated to WorkOS, so MFA
   and SSO policies are the customer's identity provider's.
7. **Beta connectors** (Cursor, Azure OpenAI, AWS Bedrock, Google) have not been tested
   against real accounts; their handling of unexpected responses is tested only against
   fakes.
