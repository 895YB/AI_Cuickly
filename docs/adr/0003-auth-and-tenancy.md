# ADR 0003: Authentication, sessions and tenant isolation

**Date:** 2026-12-09 · **Status:** Accepted (Phase 3)

## Authentication
- **WorkOS AuthKit** handles sign-in: the hosted UI, SSO later, and MFA. We exchange the one-time code server-side and keep **no WorkOS tokens**.
  The client is written against WorkOS's documented User Management API. It is tested with mocked HTTP only.
  **It is not verified against a real WorkOS environment yet**, which needs your WorkOS account (see README).
- **`AUTH_PROVIDER=dev`** is a password-less login for local development and tests. The settings validation refuses it when
  `APP_ENV` is `staging` or `production`, and the route checks again.
- Accounts are linked by email only when WorkOS reports the email as **verified**.
- **Email codes (one-time passwords):** sign-in and sign-up use WorkOS **Magic Auth**, a
  six-digit single-use code emailed by WorkOS that expires after 10 minutes. It is enabled in the
  WorkOS dashboard. New accounts always confirm their email with a code (WorkOS email
  verification is always on), and the callback refuses unverified emails. The login page has
  **Sign in with email** and **Create an account**; `/auth/login?screen=sign-up` opens AuthKit's
  sign-up screen (`screen_hint`). Cairn does not generate or store codes itself, which keeps code
  storage, guess limits and email delivery with WorkOS. Chosen 2026-12-10 over Cairn-issued codes
  over our own SMTP. The public demo (`AUTH_PROVIDER=guest`) keeps its anonymous guest access,
  with no email.

## Sessions
- Sessions live on the server: a random 256-bit token sits in an `HttpOnly`, `SameSite=Lax` cookie (`Secure` is required in staging and production).
  The database stores only the token's SHA-256 hash. Logout revokes the session on the server.
- **CSRF:** every `POST`/`PUT`/`PATCH`/`DELETE` under `/api/` must carry an `Origin` (or `Referer`) from the allowed frontend origins.
  A cross-site page cannot forge that header. `SameSite=Lax` adds a second layer.
- OAuth `state` is HMAC-signed with an expiry, in a short-lived cookie scoped to `/api/v1/auth`. Redirect targets after login must be same-site relative paths.

## Tenant isolation (defense in depth)
1. **API:** `X-Org-Id` plus a membership check on every org-scoped route (`require(permission)`). A non-member gets the same 403 for a real and a non-existent organization.
2. **PostgreSQL row-level security**, enabled and **forced** on every tenant table. Policies compare `org_id` with the transaction-local `app.current_org`,
   which the app sets at the start of every transaction (`after_begin` event), so it cannot leak across pooled connections.
3. **Least-privilege database role:** the API connects as `cairn_api`, a member of the `cairn_app` role. It is not a superuser, not the table owner, and has no `BYPASSRLS`.
   It can `INSERT`/`SELECT` the audit log but never `UPDATE` or `DELETE` it. Migrations run as the owner (`MIGRATION_DATABASE_URL`).
4. **Composite foreign keys** `(org_id, x_id)` make cross-organization references impossible, even for the owner.
5. **Tests:** `backend/tests/test_tenant_isolation.py` attacks both layers. A coverage test fails if a new org-scoped GET route is added without being listed there.

Global tables (`users`, `sessions`) have no RLS. Only authentication code and membership joins read them.

## Roles
Roles are defined in code (`owner`, `admin`, `finance`, `team_lead`, `viewer`), and routes check **permissions**, not role names.
Custom roles will need a table later. Team-lead scoping (which teams a lead sees) arrives with spend data in Phase 6/7.

## Deviations from the Phase 1 API spec
- `GET/PATCH /orgs/current`, with the organization in `X-Org-Id`, instead of `/orgs/{id}`. There is one way to select an organization.
- `POST /invitations/lookup` (token in the body) instead of a GET. This keeps tokens out of URLs and access logs.
- Directory lists use `limit`/`offset` (directories are small). The audit log uses a keyset cursor, as specified.
- Invitation emails are not sent yet. The API returns the accept link for the admin to share. An email provider comes in a later phase.
