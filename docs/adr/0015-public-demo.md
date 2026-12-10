# ADR 0015: Public demo with guest access (Vercel + Render)

**Status:** Accepted 2026-12-10 (owner chose guest access only). Not deployed.

## Context

The owner wants a public, interactive demo for prospective startup customers, on Vercel for the
frontend and Render for the backend, separate from the production SaaS. Until now every visitor
had to sign in through WorkOS before opening a demo workspace, which adds friction and requires
a WorkOS account for a demo.

## Decision

1. **A separate deployment, `APP_ENV=demo`, with guest access only (`AUTH_PROVIDER=guest`).**
   - `POST /api/v1/auth/guest` creates a temporary user (`is_guest`, address
     `guest-…@guest.invalid`), its own demo organization and a session, all lasting
     `DEMO_GUEST_TTL_HOURS` (default 4).
   - The configuration refuses any other sign-in in the demo, and guest access anywhere except
     the demo, local and test.
   - The transport guards are the same as production: HTTPS URLs, secure cookies, a real session
     secret.
2. **Demo-only data.** On a guest deployment, `POST /orgs` returns 403, so only demo
   organizations exist. Demo organizations already refuse provider connections (Phase 5), so the
   demo needs no credential vault key and stores no customer data.
3. **Isolation is unchanged.** Each guest is an ordinary user who owns one organization.
   - Row-level security and the least-privilege API role apply exactly as in production.
   - On a managed database, `python -m app.ops.create_app_role` creates that role, because there
     is no init script.
4. **Cleanup.** Migration 0012 adds `cairn_purge_guests(hours)`, a SECURITY DEFINER function in
   the pattern of 0011, with owner-only policies.
   - The hourly `cairn.purge_guests` task calls it. It deletes guest users older than the TTL,
     and demo organizations whose members are all such guests; their rows cascade.
   - Organizations with any other member are never touched. On deployments without guests it
     deletes nothing.
5. **Abuse limits.**
   - New guests: per IP address (10 per hour) and in total (300 per hour). The total is
     independent of the client address.
   - The existing per-session API limit, set to 300 a minute in the demo.
6. **Same-origin through Vercel rewrites.** The browser talks only to the Vercel origin, which
   proxies `/api` to Render. The session cookie stays first-party, and the CSRF Origin check and
   CSP are unchanged. `VITE_API_BASE_URL` stays empty.
7. **Celery stays Celery.** Render runs one web service, one worker and one beat, from the same
   image as production. Nothing moved to serverless functions.

## Consequences

- **The Render URL is public.** A caller who bypasses Vercel can forge `X-Forwarded-For` and
  avoid the per-address guest limit. The total cap still bounds them.
- **Demo-request leads are real data.** The homepage's demo-request form still stores the
  prospect's name, email and IP in the demo database (deleted after 365 days). They are not
  emailed anywhere (no SMTP), and the owner reads them only through the database.
- **Changes to watch for a security review:** the demo runs a second sign-in path, a new
  SECURITY DEFINER function, and owner-only policies on `organizations` (DELETE) and
  `memberships` (SELECT). The external penetration test (ADR 0012) does not cover the demo
  unless it is added to its scope.
- **Cost:** about $57 a month, as estimated in `docs/operations/demo-deployment.md`.
