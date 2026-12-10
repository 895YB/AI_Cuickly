# Incident response

For outages, data problems and security incidents in a Cairn deployment. Keep a written
timeline (UTC) from the first minute; it becomes the post-incident review.

## Severity

| Level | Examples | Response |
|---|---|---|
| SEV1 | Data of one organization visible to another; credentials or the master key exposed; production down | Immediately, all hands, owner informed at once |
| SEV2 | Syncs or alerts stopped for all customers; backups failing; elevated 5xx | Within 1 hour |
| SEV3 | One integration or one customer affected; degraded performance | Next working day |

## First 15 minutes (any severity)

1. Acknowledge the alert; name one incident lead.
2. Check `/readyz`, `/healthz/jobs`, `docker compose … ps`, and the API logs around the start
   time ([monitoring.md](monitoring.md#troubleshooting)).
3. If a release went out in the last hours, roll back first and diagnose afterwards
   ([deployment.md](deployment.md#releasing-a-new-version)).
4. Collect `trace_id`s from user reports; each finds its request in the logs.

## Security incidents

**Suspected cross-organization data exposure (SEV1)**

1. Preserve evidence: copy the logs and take a database backup (`backup.sh once`) before
   changing anything.
2. Contain: if the path is known, block it at the proxy (a Caddy `respond 404` for that
   route) or stop the API. Correctness over availability.
3. Establish scope from the audit log (`audit_events`, per organization) and request logs
   (`request_id`, `client`, `path`).
4. Fix with a regression test in `tests/test_tenant_isolation.py`, release, verify.
5. Notify affected customers and, where required, regulators within the legal deadlines
   (GDPR: 72 hours from awareness). The owner decides on notification wording.

**Leaked secret** (in a log, commit, ticket or chat)

| Secret | Rotate by | Effect |
|---|---|---|
| `SESSION_SECRET` | New value in `.env.production`, restart `api` | Signed OAuth state in flight becomes invalid; sessions themselves are random tokens and stay valid. To sign everyone out, also run `UPDATE sessions SET revoked_at = now() WHERE revoked_at IS NULL;` as the owner. |
| Database passwords | `ALTER ROLE … PASSWORD …`, update `.env.production`, restart | Brief reconnects |
| `REDIS_PASSWORD` | Update `.env.production`, `up -d` | Queued tasks are re-created by the next schedule |
| `WORKOS_API_KEY` | WorkOS dashboard, then restart | — |
| `CREDENTIALS_MASTER_KEY` | Treat stored provider credentials as exposed only if the database was also exposed. There is no in-place rotation yet: set a new key, then customers reconnect each integration (Integrations page → rotate credential); tell customers to revoke the old provider keys. | Integrations fail until reconnected |
| A customer's provider key | The customer revokes it at the provider and rotates it in Cairn. Deleting an integration in Cairn deletes the encrypted credential but cannot revoke it at the provider. | — |

If a secret was committed to git, rotating it is mandatory; rewriting history is not enough
(gitleaks in CI scans the full history).

**Vulnerability report from outside:** acknowledge within 3 working days through the channel in
`SECURITY.md`, reproduce on a non-production stack, fix, credit the reporter if they wish.

## Data loss or corruption

1. Stop writers (`stop api worker beat`), keep the damaged database, decide with the owner
   whether to restore ([backup-restore.md](backup-restore.md#restoring)).
2. After a restore, provider spend refills from re-syncs; manual entries after the backup are
   lost and customers must be told.

## Afterwards

Within 5 working days: a blameless review with the timeline, cause, what detected it, what
slowed the response, and follow-up tasks (each with an owner). Add a test or alert so the same
failure is caught automatically next time.
