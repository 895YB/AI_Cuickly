#!/usr/bin/env bash
# HTTP checks for a PUBLIC DEMO deployment (APP_ENV=demo, guest access), from outside:
#   infra/smoke/demo-check.sh https://<your-demo>.vercel.app
#   CHECK_RATE_LIMIT=N ...   also prove the guest limit (N more sign-ins); this uses up your
#                            address's allowance for an hour
# Creates two short-lived guest workspaces (deleted by the hourly purge). Sends no secrets.
# infra/smoke/demo-smoke.sh runs the same checks against a local rehearsal of the stack.
set -uo pipefail
B=${1:?usage: demo-check.sh https://<demo-url>}
B=${B%/}
O=(-H "Origin: $B")
PY=${PYTHON:-python3}
fail=0
JAR_A=$(mktemp) JAR_B=$(mktemp)
trap 'rm -f "$JAR_A" "$JAR_B"' EXIT

check() {  # check NAME EXPECTED_STATUS URL [curl args...]
  local name=$1 want=$2 url=$3; shift 3
  local got; got=$(curl -sk -o /dev/null -w '%{http_code}' "$@" "$url" || true)
  if [ "$got" = "$want" ]; then echo "ok    $name ($got)"; else echo "FAIL  $name: got $got, want $want"; fail=1; fi
}
expect() {  # expect NAME PYTHON_EXPR_ON_j URL [curl args...]  (j = the JSON response)
  local name=$1 expr=$2 url=$3; shift 3
  if curl -sk "$@" "$url" | "$PY" -c "import json,sys; j=json.load(sys.stdin); sys.exit(0 if ($expr) else 1)"; then
    echo "ok    $name"; else echo "FAIL  $name"; fail=1; fi
}
header() {  # header NAME URL PATTERN
  if curl -sk -o /dev/null -D - "$2" | grep -qi "$3"; then echo "ok    $1"; else echo "FAIL  $1"; fail=1; fi
}
check() {  # check NAME EXPECTED_STATUS URL [curl args...]
  local name=$1 want=$2 url=$3; shift 3
  local got; got=$(curl -sk -o /dev/null -w '%{http_code}' "$@" "$url" || true)
  if [ "$got" = "$want" ]; then echo "ok    $name ($got)"; else echo "FAIL  $name: got $got, want $want"; fail=1; fi
}
expect() {  # expect NAME PYTHON_EXPR_ON_j URL [curl args...]  (j = the JSON response)
  local name=$1 expr=$2 url=$3; shift 3
  if curl -sk "$@" "$url" | "$PY" -c "import json,sys; j=json.load(sys.stdin); sys.exit(0 if ($expr) else 1)"; then
    echo "ok    $name"; else echo "FAIL  $name"; fail=1; fi
}

check  "liveness"                        200 $B/healthz
check  "readiness (db, redis, migrated)" 200 $B/readyz
check  "homepage"                        200 $B/
check  "app route served the SPA"        200 $B/app/overview
check  "deep link served the SPA"        200 $B/app/settings/account
asset=$(curl -sk $B/app.html | grep -o '/assets/index-[A-Za-z0-9_-]*\.js' | head -1)
check  "app bundle"                      200 "$B$asset"
check  "source maps are not served"      404 "$B$asset.map"
header "CSP"                             $B/app "content-security-policy: default-src 'self'"
header "no framing"                      $B/app 'x-frame-options: DENY'
check  "interactive API docs are off"    404 $B/api/docs
check  "dev sign-in is off"              404 $B/api/v1/auth/dev-login -X POST "${O[@]}" -H "Content-Type: application/json" -d '{"email":"x@example.com"}'
check  "WorkOS sign-in is off"           404 $B/api/v1/auth/login
expect "sign-in is guest only"           "j=={'provider':'guest','guest_ttl_hours':4}" $B/api/v1/auth/config
check  "guest sign-in needs our Origin"  403 $B/api/v1/auth/guest -X POST -H "Origin: https://evil.example"

# Guest A: a private demo workspace.
ORG_A=$(curl -sk -c "$JAR_A" -X POST "${O[@]}" $B/api/v1/auth/guest | "$PY" -c "import json,sys; print(json.load(sys.stdin)['org_id'])")
A=(-b "$JAR_A" "${O[@]}" -H "X-Org-Id: $ORG_A")
W="start=$(date -u -d '-29 days' +%F 2>/dev/null || date -u -v-29d +%F)&end=$(date -u +%F)"
expect "guest owns one demo workspace"   "[(m['role'],m['is_demo']) for m in j['memberships']]==[('owner',True)] and j['email'].endswith('@guest.invalid')" $B/api/v1/me "${A[@]}"
expect "overview: sample data in USD"    "j['evidence']=='demo' and j['currency']=='USD' and len(j['daily'])>0" "$B/api/v1/overview?$W" "${A[@]}"
expect "budgets: labelled demo rows"     "len(j)>0 and all(b['demo'] for b in j)" $B/api/v1/budgets "${A[@]}"
expect "app registry: demo apps"         "len(j['apps'])>0 and all(a['demo'] for a in j['apps'])" "$B/api/v1/applications?$W" "${A[@]}"
check  "adoption"                        200 "$B/api/v1/adoption?$W" "${A[@]}"
check  "ROI estimate"                    200 "$B/api/v1/roi/estimate?$W" "${A[@]}"
check  "optimization"                    200 $B/api/v1/recommendations "${A[@]}"
if curl -sk "${A[@]}" "$B/api/v1/spend/export.csv?$W" | "$PY" -c "
import sys; rows = sys.stdin.read().strip().splitlines()
assert rows[0].startswith('date,provider,cost_usd,') and len(rows) > 1
assert all(r.endswith(',demo') for r in rows[1:]) and not any(c in ''.join(rows) for c in '₹€£')"; then
  echo "ok    CSV export: USD, every row marked demo"; else echo "FAIL  CSV export"; fail=1; fi
check  "budget create (guest's own)"     201 $B/api/v1/budgets -X POST "${A[@]}" -H "Content-Type: application/json" -d '{"name":"Mine","scope_type":"org","period":"monthly","amount":"1000.00"}'
check  "no real organizations"           403 $B/api/v1/orgs -X POST -b "$JAR_A" "${O[@]}" -H "Content-Type: application/json" -d '{"name":"Acme"}'
check  "no real provider connections"    400 $B/api/v1/integrations -X POST "${A[@]}" -H "Content-Type: application/json" -d '{"provider":"openai","name":"x","api_key":"sk-admin-0123456789"}'

# Guest B cannot reach guest A's workspace.
curl -sk -o /dev/null -c "$JAR_B" -X POST "${O[@]}" $B/api/v1/auth/guest
check  "guests are isolated"             403 $B/api/v1/budgets -b "$JAR_B" "${O[@]}" -H "X-Org-Id: $ORG_A"
# Abuse protection: only when asked (it uses up this address's guest allowance for an hour).
if [ -n "${CHECK_RATE_LIMIT:-}" ]; then
  for _ in $(seq "$CHECK_RATE_LIMIT"); do curl -sk -o /dev/null -X POST "${O[@]}" $B/api/v1/auth/guest; done
  check "guest sign-in is rate limited"  429 $B/api/v1/auth/guest -X POST "${O[@]}"
fi
expect "guest still signed in"           "j['memberships']" $B/api/v1/me "${A[@]}"


if [ "$fail" != 0 ]; then echo "Demo checks FAILED"; exit 1; fi
echo "Demo checks passed"
