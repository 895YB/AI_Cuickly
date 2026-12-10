# Security policy

## Reporting a vulnerability

Please report suspected vulnerabilities privately. Do not open a public GitHub issue for a
security problem.

- **A running Cairn deployment** publishes its reporting address at
  `https://<its domain>/.well-known/security.txt` ([RFC 9116](https://www.rfc-editor.org/rfc/rfc9116)).
  The operator sets it with `SECURITY_CONTACT` (a `mailto:` or `https:` URI); until it is set,
  that file returns 404.
- **This repository:** the owner's reporting address is **not yet confirmed**. It will be
  added here when the owner chooses it; none is invented in the meantime.

Include what you found, how to reproduce it, and what an attacker could do with it. Do not
access, change or keep data that is not yours, and stop as soon as you have shown the
problem. We will acknowledge the report within 3 working days, keep you informed, and credit
you if you wish.

## What is in scope

The Cairn application in this repository: the API (`backend/`), the web app
(`frontend/`), their container images and the production configuration
(`docker-compose.prod.yml`, `infra/`). See
[docs/security/pentest.md](docs/security/pentest.md) for the full scope and the rules for
testing, and [docs/security/threat-model.md](docs/security/threat-model.md) for the risks
we already know about.

## Supported versions

Only the latest release tag on `main` is supported.

Customer data deletion: owners delete an organization and all of its data in Settings →
Organization; each person can delete their own account in Settings → Your account. Retention
periods are listed in [docs/legal/data-handling.md](docs/legal/data-handling.md). Cairn's production configuration is ready
(Phase 13), but no production deployment exists yet, and the external penetration test has
not been carried out.
