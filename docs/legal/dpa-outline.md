# Data processing agreement: OUTLINE and factual annexes

> **OUTLINE ONLY. Not legal text, not reviewed, not published.** The clauses must be written
> with a lawyer (for EU/UK customers, usually around the Standard Contractual Clauses). The
> annexes below are factual and come from [data-handling.md](data-handling.md).

## Clauses the lawyer must write

1. Parties, roles (customer = controller, Cairn operator = processor) [LEGAL: confirm].
2. Processing only on documented instructions.
3. Confidentiality of personnel.
4. Security measures (Annex 2).
5. Sub-processors: list (Annex 3), notice of changes [LEGAL: notice period], objection right.
6. Assistance with data-subject requests and impact assessments.
7. Personal data breach notification [LEGAL: deadline; the runbook in
   [incident-response.md](../operations/incident-response.md) assumes notification without
   undue delay and plans for the GDPR's 72 hours].
8. Deletion or return at the end of the service (Settings → Organization deletes everything
   immediately; backups expire within the backup retention).
9. Audits and information.
10. International transfers [LEGAL: mechanism].
11. Liability and precedence [LEGAL].

## Annex 1: Processing details

- **Subject matter and purpose:** showing the customer its AI tool spend, usage and adoption,
  and recording its budgets and decisions.
- **Duration:** the term of the agreement, then deletion as in clause 8.
- **Data subjects:** the customer's employees and contractors who sign in, are listed in its
  directory, or hold seats in connected tools.
- **Categories of personal data:** work email, name, job title, team and department; seat
  assignment and activity dates; IP address and user agent in sessions and the audit log;
  names of provider projects, workspaces and API keys (not key values).
- **Special categories:** none intended. Cairn does not request prompt or response content.

## Annex 2: Technical and organizational measures (as implemented)

- Per-organization isolation with PostgreSQL row-level security, forced for the application
  role; tested on every build.
- Provider credentials encrypted with AES-256-GCM under a per-organization key, itself wrapped
  by a master key kept outside the database.
- HTTPS (TLS) with automatic certificates; HSTS and a strict content security policy.
- Role-based access (owner, admin, finance, team lead, viewer); team leads limited to their
  teams; an audit log of changes.
- Sign-in delegated to WorkOS (SSO and MFA policies of the customer's identity provider).
- Rate limiting; request-size limits; secrets scrubbed from errors and logs.
- Nightly database backups with a health check; restore procedure documented and tested in CI.
- Dependency, image, secret and static-analysis scans on every build.
- [OWNER: organizational measures: who has production access, how access is granted and
  reviewed, staff confidentiality, disk encryption at the host.]
- Not yet done: an external penetration test ([pentest.md](../security/pentest.md)).

## Annex 3: Sub-processors

| Sub-processor | Purpose | Location |
|---|---|---|
| [OWNER: hosting provider] | Hosting, database, backups | [OWNER] |
| WorkOS | Sign-in | [OWNER: confirm from WorkOS's documentation] |
| [OWNER: email provider] | Alert email | [OWNER] |
| [OWNER: off-site backup storage, if any] | Backup copies | [OWNER] |
