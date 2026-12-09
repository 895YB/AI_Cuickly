# Security policy

## Reporting a vulnerability

Please report suspected vulnerabilities privately to **[security contact to be confirmed]**.
Do not open a public GitHub issue for a security problem.

Include what you found, how to reproduce it, and what an attacker could do with it. Do not
access, change or keep data that is not yours, and stop as soon as you have shown the
problem. We will acknowledge the report, keep you informed, and credit you if you wish.

## What is in scope

The Cairn application in this repository: the API (`backend/`), the web app
(`frontend/`) and their container images. See
[docs/security/pentest.md](docs/security/pentest.md) for the full scope and the rules for
testing, and [docs/security/threat-model.md](docs/security/threat-model.md) for the risks
we already know about.

## Supported versions

Only the latest commit on `main` is supported. Cairn is not yet in production (Phase 13).
