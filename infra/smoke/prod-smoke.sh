#!/usr/bin/env bash
# Starts docker-compose.prod.yml on this machine with DOMAIN=localhost (Caddy's local CA,
# no real certificate), throwaway secrets and fake WorkOS credentials, then checks what a
# production deployment must do. Used by CI (job prod-smoke) and before a release.
#   infra/smoke/prod-smoke.sh          run the checks, then remove the stack and its volumes
#   KEEP=1 infra/smoke/prod-smoke.sh   leave it running to inspect
# Needs ports 80 and 443 free. Never point it at a real .env.production: it writes its own.
set -euo pipefail
cd "$(dirname "$0")/../.."

ENV_FILE=.env.prod-smoke
COMPOSE=(docker compose -p cairn-prod-smoke --env-file "$ENV_FILE" -f docker-compose.prod.yml)
export CAIRN_ENV_FILE="$ENV_FILE"
fail=0

"${PYTHON:-python3}" - "$ENV_FILE" <<'PY'
import base64, os, secrets, sys
text = open(".env.production.example", encoding="utf-8").read()
values = {
    "DOMAIN": "localhost", "ACME_EMAIL": "smoke-test@example.com", "CAIRN_VERSION": "smoke",
    "FRONTEND_URL": "https://localhost", "CORS_ORIGINS": "https://localhost",
    "WORKOS_REDIRECT_URI": "https://localhost/api/v1/auth/callback",
    "WORKOS_CLIENT_ID": "client_smoke_not_real", "WORKOS_API_KEY": "sk_smoke_not_real",
    "SESSION_SECRET": secrets.token_urlsafe(48),
    "CREDENTIALS_MASTER_KEY": base64.b64encode(os.urandom(32)).decode(),
    "POSTGRES_PASSWORD": secrets.token_hex(16), "APP_DB_PASSWORD": secrets.token_hex(16),
    "REDIS_PASSWORD": secrets.token_hex(16),
    "SECURITY_CONTACT": "mailto:security@example.com",
}
lines = []
for line in text.splitlines():
    key = line.split("=", 1)[0]
    lines.append(f"{key}={values[key]}" if key in values and "=" in line else line)
open(sys.argv[1], "w", encoding="utf-8").write("\n".join(lines) + "\n")
PY

cleanup() {
  if [ "$fail" != 0 ]; then "${COMPOSE[@]}" logs --no-color --tail=80 || true; fi
  if [ "${KEEP:-0}" != 1 ]; then "${COMPOSE[@]}" down -v --remove-orphans >/dev/null 2>&1 || true; rm -f "$ENV_FILE"; fi
}
trap cleanup EXIT

"${COMPOSE[@]}" up -d --build --wait --wait-timeout 300 caddy api web worker backup

check() {  # check NAME EXPECTED_STATUS URL [curl args...]
  local name=$1 want=$2 url=$3; shift 3
  local got; got=$(curl -sk -o /dev/null -w '%{http_code}' "$@" "$url" || true)
  if [ "$got" = "$want" ]; then echo "ok    $name ($got)"; else echo "FAIL  $name: got $got, want $want"; fail=1; fi
}
header() {  # header NAME URL PATTERN (a GET: the API answers HEAD with 405)
  if curl -sk -o /dev/null -D - "$2" | grep -qi "$3"; then echo "ok    $1"; else echo "FAIL  $1"; fail=1; fi
}

check "liveness"                     200 https://localhost/healthz
check "readiness (db, redis, migrated)" 200 https://localhost/readyz
check "homepage"                     200 https://localhost/
check "app route served the SPA"     200 https://localhost/app/overview
check "API metadata"                 200 https://localhost/api/v1/meta
check "API requires sign-in"         401 https://localhost/api/v1/me
check "dev sign-in is off"           404 https://localhost/api/v1/auth/dev-login -X POST   -H "Origin: https://localhost" -H "Content-Type: application/json" -d '{"email":"smoke@example.com"}'
check "interactive API docs are off" 404 https://localhost/api/docs
check "demo guest sign-in is off"     404 https://localhost/api/v1/auth/guest -X POST -H "Origin: https://localhost"
check "security.txt"                 200 https://localhost/.well-known/security.txt
check "HTTP redirects to HTTPS"      308 http://localhost/app
asset=$(curl -sk https://localhost/app.html | grep -o '/assets/index-[A-Za-z0-9_-]*\.js' | head -1)
check "source maps are not served"   404 "https://localhost${asset}.map"
header "HSTS"                        https://localhost/app 'strict-transport-security: max-age='
header "CSP"                         https://localhost/app "content-security-policy: default-src 'self'"
header "API responses not cached"    https://localhost/api/v1/meta 'cache-control: no-store'

# Worker and broker: a heartbeat round trip turns /healthz/jobs from 503 to 200.
"${COMPOSE[@]}" exec -T worker python -c \
  "from app.worker.celery_app import heartbeat; assert heartbeat.delay().get(timeout=60) == 'ok'"
check "background jobs healthy"      200 https://localhost/healthz/jobs

# Backups: take one, restore it into a scratch database, compare schema and grants.
"${COMPOSE[@]}" exec -T backup sh -ec '
  /bin/sh /backup/backup.sh once >/dev/null
  latest=$(ls -t /backups/cairn-*.dump | head -1)
  createdb cairn_restore_check
  pg_restore --exit-on-error -d cairn_restore_check "$latest"
  a=$(psql -d cairn -tAc "SELECT (SELECT version_num FROM alembic_version), (SELECT count(*) FROM pg_policies)")
  b=$(psql -d cairn_restore_check -tAc "SELECT (SELECT version_num FROM alembic_version), (SELECT count(*) FROM pg_policies)")
  g=$(psql -d cairn_restore_check -tAc "SELECT has_table_privilege(\$\$cairn_api\$\$, \$\$organizations\$\$, \$\$SELECT\$\$)")
  dropdb cairn_restore_check
  [ "$a" = "$b" ] && [ "$g" = t ] && echo "ok    backup restores (revision|policies $b, API grants kept)"
  /bin/sh /backup/backup.sh check >/dev/null' || { echo "FAIL  backup and restore"; fail=1; }

if [ "$fail" != 0 ]; then echo "Production smoke test FAILED"; exit 1; fi
echo "Production smoke test passed"
