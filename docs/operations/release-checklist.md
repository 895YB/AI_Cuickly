# Production release checklist

Copy this list into the release's issue or pull request and tick each item. "Code complete",
"tests passed", "providers validated", "security audit passed" and "deployed" are separate
states; do not report one as another.

## One-time, before the first production launch

Owner decisions and accounts (cannot be done from the repository):

- [ ] Hosting chosen and paid for; host prepared as in [deployment.md](deployment.md#host-requirements).
- [ ] Domain and DNS record pointing at the host.
- [ ] WorkOS production environment with the production redirect URI and Magic Auth on; a new
      account receives its email code and can sign in with it. Optional: WorkOS sends from your
      own email domain.
- [ ] SMTP provider configured and a test alert received.
- [ ] Security contact chosen: `SECURITY_CONTACT` set, `SECURITY.md` updated, `/.well-known/security.txt` returns it.
- [ ] Privacy policy, terms of service and DPA written by the owner (with legal advice) and published; the `/privacy`, `/terms`, `/dpa` pages say they are not written yet. Starting points, with every owner and legal decision marked: [docs/legal/](../legal/README.md).
- [ ] Data deletion checked on staging: delete a test organization (Settings → Organization) and a test account (Settings → Your account); the nightly purge (`retention.purged` in the worker log) ran.
- [ ] Off-site backup copy configured ([backup-restore.md](backup-restore.md#the-bundled-backup-service)) and one restore drill done.
- [ ] Uptime checks and log alerts from [monitoring.md](monitoring.md#alerts-to-configure) set up, and each alert fired once in a test.
- [ ] Staging deployment from the same configuration, with its own host, accounts and secrets ([staging.md](staging.md)).
- [ ] External penetration test run against staging under a signed engagement ([docs/security/pentest.md](../security/pentest.md)); HIGH/CRITICAL findings fixed and retested.
- [ ] Connector status reviewed: only connectors validated on a real account show *Available* ([integration validation](../integrations/validation.md)).

## Every release

- [ ] CI green on the exact commit: backend (lint, types, tests, coverage floor, migration check and round trip), frontend (lint, types, tests, coverage floors, build, currency check), docker (images, production compose and Caddyfile, production image imports, Trivy), security (pip-audit, npm audit, gitleaks, Semgrep), end-to-end + k6 smoke, prod-smoke.
- [ ] Migrations in this release reviewed against the rules in [migrations.md](migrations.md#writing-a-migration); additive only, or a plan for the overlap.
- [ ] Release tagged (`git tag vX.Y.Z`), `CAIRN_VERSION` noted, previous tag noted for rollback.
- [ ] Backup taken just before deploying (`backup.sh once`).
- [ ] Deployed ([deployment.md](deployment.md#releasing-a-new-version)).
- [ ] After deploying: `/readyz` ready, `/healthz/jobs` ok, sign-in works, Overview loads for a real organization, one integration's **Sync now** succeeds, no new `unhandled_exception` in the logs for 30 minutes.
- [ ] Release notes written; customer-visible changes announced.
