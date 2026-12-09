# Security

| Document | What it covers |
|---|---|
| [threat-model.md](threat-model.md) | What Cairn protects, from whom, how, and the risks that remain |
| [pentest.md](pentest.md) | Penetration test scope, rules of engagement, test accounts |
| [scans.md](scans.md) | Automated scans: tools, what fails CI, latest results |
| [dependencies.md](dependencies.md) | Hash-pinned lock files and how to update them |
| [../testing.md](../testing.md) | Unit, end-to-end and load tests, coverage floors |
| [../../SECURITY.md](../../SECURITY.md) | How to report a vulnerability |

## Controls at a glance

- **Tenant isolation in the database.** Every tenant table has forced row-level security;
  the API connects as a role that cannot bypass it, and each request sets the organization.
  A test fails if a new tenant table is added without a policy (`test_hardening.py`), and
  another reads every org-scoped endpoint as a second organization
  (`test_tenant_isolation.py`).
- **Every route signs in, except a reviewed list.** A test enumerates every API route and
  fails if one outside the public list answers without a session.
- **Provider credentials** are sealed with AES-256-GCM under a per-organization data key,
  itself sealed under the installation's master key; they are never returned by the API,
  logged, or shown except as a short hint.
- **Sessions:** random tokens, stored only as hashes, in an `HttpOnly`, `SameSite=Lax`
  cookie (`Secure` outside local development), revocable on sign-out.
- **Cross-site requests:** state-changing requests must carry an allowed `Origin`.
- **Abuse limits:** 600 API requests per minute per session, tighter limits on sign-in,
  and a 6 MiB request body cap (all configurable).
- **Responses:** API responses are `Cache-Control: no-store`; security headers and a strict
  Content Security Policy on the web app; HSTS when cookies are secure.
- **Supply chain:** hash-pinned Python dependencies, a production image without dev tools,
  non-root containers, and dependency, secret, static-analysis and image scans in CI.
