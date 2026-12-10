# Data handling facts (from the code)

This page states what Cairn actually collects, where it is stored, who can see it, how long it
is kept and how it is deleted. It is written from the code as of 2026-12-10 so the owner and a
lawyer can write the privacy policy and the DPA from facts. It is not itself a policy.

## Roles

For customer organizations, Cairn is a **processor**: the customer decides which providers to
connect and which people to list in the directory. For its own website visitors who request a
demo, and for account holders' sign-in data, the operator of Cairn is the **controller**.
**[LEGAL: confirm this characterization.]**

## What is collected

| Data | Personal data in it | Source | Where (table) |
|---|---|---|---|
| Account | Email, name, WorkOS user ID, last sign-in time | WorkOS at sign-in | `users` |
| Sessions | IP address, user agent, timestamps (the cookie holds a random token; only its hash is stored) | The browser | `sessions` |
| Memberships and invitations | Email of the invitee, role, who invited | Organization admins | `memberships`, `invitations` |
| Directory | Work email, full name, job title, team, department | Admins (form or CSV upload) or Google Workspace | `people`, `teams`, `departments` |
| Provider usage and cost | Usage and cost **metadata**: model, token counts, dollar amounts, project/workspace and API-key **names** (never key values), dates. No prompts, responses or source code are requested from any provider. | OpenAI, Anthropic, Azure, AWS, Google APIs | `raw_usage_records`, `usage_facts_daily`, `external_entities` |
| Seat and activity data | Per-person seat assignment and daily active/last-activity dates, keyed by the person's login or email at GitHub or Cursor | GitHub Copilot, Cursor | `seats`, `user_activity_daily`, `identity_links` |
| Provider credentials | Admin keys and tokens the customer connects | The customer | `integrations.credential`, encrypted with AES-256-GCM under a per-organization key, itself wrapped by `CREDENTIALS_MASTER_KEY` |
| Audit log | Actor, action, before/after values (secrets excluded), IP address, user agent | Every change | `audit_logs` |
| Demo requests | Name, work email, company, role, spend bracket, IP address | Homepage form | `demo_requests` |
| Application logs | Per request: method, path, status, duration, request ID, client IP. Some events add user, organization or integration IDs. No request bodies, cookies or secrets. | The API | Container logs (5 × 20 MB per container on the host) and any log service the operator adds |

**Cookies:** one first-party, HttpOnly, SameSite=Lax session cookie (Secure in production),
plus a short-lived signed state cookie during WorkOS sign-in. No analytics, advertising or
third-party cookies. The browser's local storage keeps the selected organization and the
chosen theme.

## Who receives it (sub-processors)

| Recipient | Purpose | Data |
|---|---|---|
| **[OWNER: hosting provider and region]** | Runs the servers, database and backups | Everything above |
| WorkOS | Sign-in (SSO, magic link) | Email, name, sign-in events |
| **[OWNER: SMTP provider]** | Alert email | Recipient emails, alert text (amounts, budget and project names) |
| **[OWNER: off-site backup storage, if used]** | Backup copies | Database dumps |
| AI and identity providers the customer connects | Cairn reads from them with the customer's credentials | Cairn sends only the API requests needed to read usage, cost, seats and directory data |

## Where and how it is protected

- Tenant isolation: every organization's rows are protected by PostgreSQL row-level security,
  forced for the application role, and tested on every build.
- Encryption: provider credentials encrypted at the application level (above). In transit:
  HTTPS (TLS) through Caddy. At rest: **[OWNER: whether the host encrypts disks and backups;
  the bundled backup service does not encrypt dumps itself].**
- Access: role-based (owner, admin, finance, team lead, viewer); team leads see only their
  teams' spend.
- Details: [docs/security/threat-model.md](../security/threat-model.md).

## How long it is kept

| Data | Kept for | Mechanism |
|---|---|---|
| Raw provider records | 395 days by default (per organization, `organizations.retention_days`) | Nightly purge, `cairn.purge_expired` |
| Daily usage and cost totals, seats, activity, directory, audit log | Until the organization is deleted | Organization deletion |
| Sessions | Until 30 days after they expire or are revoked | Nightly purge |
| Demo requests | 365 days (`DEMO_REQUEST_RETENTION_DAYS`) | Nightly purge |
| Database backups | 14 days (`BACKUP_RETENTION_DAYS`), plus whatever the off-site copy keeps | Backup service |
| Application logs | Host log rotation (5 × 20 MB per container), or the log service's retention | Docker / log service |

## How it is deleted

- **Whole organization:** an owner deletes it in Settings → Organization (typing its name to
  confirm). Every row of that organization, in every table, is deleted immediately, including
  its encrypted credentials and its data key. Tested in `backend/tests/test_retention.py`.
  Copies remain in backups until they expire.
- **One person's account:** Settings → Your account deletes their profile, sessions and
  memberships. Audit entries they made stay, without the link to them. Refused while they are
  the only owner of an organization.
- **A person in the directory:** an admin deletes them on the Directory page.
- **An integration:** deleting it deletes its credential and all data it brought in. Cairn
  cannot revoke a key at the provider; the customer must do that in the provider's console.
- **A demo request:** deleted automatically after the retention period, or on request by the
  operator with the database owner role.

## Not yet supported (state honestly in the policy, or build first)

- A self-service export of all of an organization's data (only the spend CSV export exists).
- Changing an organization's raw-data retention from the app (it is set in the database).
- In-place rotation of `CREDENTIALS_MASTER_KEY`.
