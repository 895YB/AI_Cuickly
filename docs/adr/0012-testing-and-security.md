# ADR 0012: Testing and security hardening (Phase 12)

Status: accepted, 2026-12-10 (security contact for SECURITY.md pending)

## Context

The roadmap's Phase 12 is "coverage targets, E2E (Playwright), load tests (k6), security
review, dependency and SAST scans, pen-test prep". It gives no gate, so this ADR proposes one.
Cairn has no staging environment yet (Phase 13), so the external penetration test itself
cannot run in this phase.

## Decisions

1. **Coverage floors, not targets.** Measured coverage becomes a floor in CI (backend 90%
   on lines and branches, measured 93%; frontend 74/63/64/75% on statements, branches,
   functions and lines, measured 75.1/64.7/65.3/76.5%). A change may raise a floor and
   never lowers one. Coverage counts branches and follows async database calls (greenlet
   tracing), since line-only numbers flatter the code.
2. **End-to-end tests run against the real stack** (`docker compose up`) in a real
   browser, each test as a fresh user, so they are independent and repeatable. They fail on
   any page error, console error, 5xx, or 403. The 403 rule found a real defect: viewers
   saw Integrations and Members pages whose data their role cannot read. Those pages and
   nav items are now hidden from them, and the pages say so instead of requesting data.
3. **Load test as a regression baseline, not a capacity claim.** k6 replays the most
   common page reads on the demo workspace with thresholds (p95 under 800 ms, under 1%
   errors). Running it found the demo ledger and demo adoption generated on every request;
   they are now cached (pure functions of their inputs) and anomaly detection converts each
   series once, raising one-process throughput 2.6× and cutting read p95 from 3.4 s to
   0.93 s. With four worker processes p95 is 294 ms. Production runs about one worker per
   core (`WEB_CONCURRENCY`). Numbers are from a laptop and are labelled as such.
4. **Hardening found by the review**, each with a test:
   - provider "next page" links followed only on the provider's own host (Azure), and
     BigQuery job IDs validated before they are put into a URL;
   - a per-session API limit (600/minute) and a 6 MiB request body cap;
   - `Cache-Control: no-store` on every API response, HSTS when cookies are secure;
   - a test that every route outside a reviewed public list requires sign-in, and one that
     every tenant table has forced row-level security;
   - production refuses unsafe settings (development sign-in, short session secret,
     insecure cookies), now tested.
5. **Supply chain.** Python dependencies are installed from hash-pinned lock files; the
   production image has no development tools; containers run as non-root (the dev web
   image no longer runs as root); OS security updates are applied at build time, and the
   web image moved to nginx's maintained mainline line.
6. **Scans in CI block merges:** pip-audit, npm audit, gitleaks over the full history,
   Semgrep, and Trivy (HIGH/CRITICAL with a fix). Unfixed OS findings are reported, not
   blocking, and are picked up by rebuilding.
7. **Pen-test preparation, not a pen test.** The threat model, scope, rules of engagement
   and test-account plan are written (`docs/security/`). The test itself needs a staging
   deployment and a signed engagement, so it is scheduled for Phase 13, before launch.
8. **No invented contact.** `SECURITY.md` has a placeholder for the reporting address until
   the owner provides one.

## Proposed gate

- CI green on `main` with every job: backend and frontend coverage floors, end-to-end
  tests, the k6 smoke run, pip-audit, npm audit, gitleaks, Semgrep and Trivy.
- No open HIGH/CRITICAL finding that has a fix available.
- `docs/security/` reviewed by the owner; the `SECURITY.md` contact address supplied.
- The external penetration test carried into Phase 13 as a launch blocker.

## Consequences

- CI takes longer (the e2e job builds and starts the whole stack).
- Rebuilding images is now part of keeping them secure; Phase 13 should schedule it.
- Remaining risks are listed in `docs/security/threat-model.md`.
