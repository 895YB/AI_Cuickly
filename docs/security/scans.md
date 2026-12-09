# Automated scans

All of these run in CI (`.github/workflows/ci.yml`) on every push and pull request; a
failure blocks the merge.

| Tool | Job | What it checks | Fails CI on |
|---|---|---|---|
| pip-audit | `security` | Python dependencies (the hashed dev lock) against known vulnerabilities | any known vulnerability |
| npm audit | `security` | JavaScript dependencies | high or critical |
| gitleaks 8.30.1 | `security` | Secrets in the entire git history | any finding not in `.gitleaksignore` |
| Semgrep 1.187.0 | `security` | Static analysis: `p/python`, `p/fastapi`, `p/react`, `p/typescript`, `p/secrets`, `p/dockerfile`, `p/nginx` | any finding |
| Trivy 0.77.0 | `docker` | Production API and web images (OS and Python packages) | high or critical **with a fix available** |
| Coverage | `backend`, `frontend` | Floors in `pyproject.toml` and `vite.config.ts` | below the floor |

## Results, 2026-12-10 (Phase 12)

| Tool | Result |
|---|---|
| pip-audit | No known vulnerabilities (75 packages in the dev lock) |
| npm audit | 0 vulnerabilities |
| gitleaks | One finding, an invented test key in `backend/tests/fakes_more.py`; marked `gitleaks:allow` and listed in `.gitleaksignore` |
| Semgrep | One finding, the frontend development image ran as root; fixed (runs as `node`) |
| Trivy, web image | 78 HIGH/CRITICAL (old Alpine 3.21 and nginx 1.27 base) → **0** after moving to the maintained `nginx-unprivileged:mainline-alpine` and applying Alpine updates at build time |
| Trivy, API image | 56 HIGH/CRITICAL in Debian packages, 9 with fixes (glibc, OpenSSL, zstd) → **0 fixable** after applying Debian updates at build time; 47 remain with no Debian fix yet. All Python packages: 0 |

## Handling findings

- **Fix available:** fix before merging (CI enforces this for Trivy, pip-audit, npm audit).
- **No fix yet** (operating-system packages): reviewed when the scan reports them, and
  picked up by rebuilding the images; rebuild at least weekly once in production (Phase 13).
- **False positive:** add the narrowest suppression (`# gitleaks:allow`, a
  `.gitleaksignore` fingerprint, `# nosemgrep: <rule>`) with a comment saying why.

## Running them locally

```bash
docker run --rm -v "$PWD:/repo" zricethezav/gitleaks:v8.30.1 git /repo --redact
docker run --rm -v "$PWD:/src" -w /src semgrep/semgrep:1.187.0 semgrep scan --error \
  --metrics=off --config p/python --config p/fastapi --config p/react --config p/typescript \
  --config p/secrets --config p/dockerfile --config p/nginx
docker build -t cairn-api ./backend && docker run --rm \
  -v /var/run/docker.sock:/var/run/docker.sock aquasec/trivy:0.77.0 image \
  --scanners vuln --severity HIGH,CRITICAL --ignore-unfixed cairn-api
(cd frontend && npm audit)
```
