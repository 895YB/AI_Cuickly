#!/usr/bin/env bash
# Rehearses the PUBLIC DEMO configuration (APP_ENV=demo, AUTH_PROVIDER=guest) on this machine:
# the same images, migrations and least-privilege database role as Render, behind a
# same-origin HTTPS proxy (Caddy here, Vercel's rewrites there), with throwaway secrets.
# It does not test Render or Vercel themselves: see docs/operations/demo-deployment.md.
#   infra/smoke/demo-smoke.sh          run the checks, then remove the stack and its volumes
#   KEEP=1 infra/smoke/demo-smoke.sh   leave it running (e.g. for e2e/demo.spec.ts)
# Needs ports 80 and 443 free. Writes its own env file; never point it at a real one.
set -euo pipefail
cd "$(dirname "$0")/../.."

ENV_FILE=.env.demo-smoke
COMPOSE=(docker compose -p cairn-demo-smoke --env-file "$ENV_FILE" -f docker-compose.prod.yml)
export CAIRN_ENV_FILE="$ENV_FILE"
fail=0

"${PYTHON:-python3}" - "$ENV_FILE" <<'PY'
import secrets, sys
text = open(".env.production.example", encoding="utf-8").read()
values = {
    "APP_ENV": "demo", "AUTH_PROVIDER": "guest",
    "DOMAIN": "localhost", "ACME_EMAIL": "smoke-test@example.com", "CAIRN_VERSION": "demo-smoke",
    "FRONTEND_URL": "https://localhost", "CORS_ORIGINS": "https://localhost",
    "WORKOS_CLIENT_ID": "", "WORKOS_API_KEY": "", "CREDENTIALS_MASTER_KEY": "",
    "SESSION_SECRET": secrets.token_urlsafe(48),
    "POSTGRES_PASSWORD": secrets.token_hex(16), "APP_DB_PASSWORD": secrets.token_hex(16),
    "REDIS_PASSWORD": secrets.token_hex(16),
}
lines, seen = [], set()
for line in text.splitlines():
    key = line.split("=", 1)[0]
    if key in values and "=" in line:
        lines.append(f"{key}={values[key]}")
        seen.add(key)
    else:
        lines.append(line)
lines += [f"{k}={v}" for k, v in values.items() if k not in seen]
lines += ["DEMO_GUEST_LIMIT_PER_IP_PER_HOUR=4"]  # demo-check makes 2 guests, then 2 more, then expects 429
open(sys.argv[1], "w", encoding="utf-8").write("\n".join(lines) + "\n")
PY

cleanup() {
  if [ "$fail" != 0 ]; then "${COMPOSE[@]}" logs --no-color --tail=80 || true; fi
  if [ "${KEEP:-0}" != 1 ]; then "${COMPOSE[@]}" down -v --remove-orphans >/dev/null 2>&1 || true; rm -f "$ENV_FILE"; fi
}
trap cleanup EXIT

"${COMPOSE[@]}" up -d --build --wait --wait-timeout 300 caddy api web worker beat

if ! CHECK_RATE_LIMIT=2 bash infra/smoke/demo-check.sh https://localhost; then fail=1; fi

# Jobs: heartbeat round trip, then the guest purge under the real database roles.
"${COMPOSE[@]}" exec -T worker python -c \
  "from app.worker.celery_app import heartbeat; assert heartbeat.delay().get(timeout=60) == 'ok'"
got=$(curl -sk -o /dev/null -w '%{http_code}' https://localhost/healthz/jobs || true)
if [ "$got" = 200 ]; then echo "ok    background jobs healthy (200)"; else echo "FAIL  background jobs: $got"; fail=1; fi
if "${COMPOSE[@]}" exec -T worker python -c "
from app.integrations.tasks import purge_guests
r = purge_guests.delay().get(timeout=60)
assert r == {'organizations': 0, 'users': 0}, r  # nobody has expired yet"; then
  echo "ok    guest purge runs as the API role (nothing expired yet)"; else echo "FAIL  guest purge"; fail=1; fi

if [ "$fail" != 0 ]; then echo "Demo smoke test FAILED"; exit 1; fi
echo "Demo smoke test passed"
