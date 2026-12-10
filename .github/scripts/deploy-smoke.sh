#!/usr/bin/env bash
# Smoke test of a fresh production stack (CI runs it after `deploy/deploy.sh localhost`).
# Checks the HTTPS redirect, HSTS and Django's deploy checks, then signs in through Caddy
# over HTTPS the way the SPA does (CSRF cookie and header, Origin) and makes a sale and a
# void, so the restore test that follows has a real day to reconcile.
#
# Never run it against a live store: it creates an owner, a product and sales.
set -euo pipefail
deploy=$(cd "$(dirname "$0")/../../deploy" && pwd)
https=${BASE_URL:-https://localhost}
http=${HTTP_URL:-http://localhost}
compose() { docker compose -f "$deploy/docker-compose.yml" "$@"; }
jar=$(mktemp)
trap 'rm -f "$jar"' EXIT

echo "HTTP redirects to HTTPS, HSTS is set, health is ok"
# Captured first: grep -q exiting early would fail curl's pipe under pipefail.
expect() { # PATTERN CURL-ARGS...
  local out
  out=$(curl -sS "${@:2}")
  grep -qi "$1" <<<"$out" || { echo "Expected '$1' from curl ${*:2}, got:" >&2; echo "$out" >&2; exit 1; }
}
expect "^location: https://" -I "$http/"
expect "^strict-transport-security: max-age=31536000" -kI "$https/"
expect '"status":"ok"' -kf "$https/api/health"
expect "<!doctype html>" -kf "$https/"

echo "Django deploy checks pass"
compose exec -T app python manage.py check --deploy --fail-level WARNING

api() { # METHOD PATH [JSON BODY]
  local csrf
  csrf=$(awk '$6 == "csrftoken" {print $7}' "$jar")
  curl -sSkf -b "$jar" -c "$jar" -X "$1" "$https$2" \
    -H "Content-Type: application/json" -H "Origin: $https" -H "X-CSRFToken: $csrf" \
    ${3:+--data "$3"}
}

echo "Sign in, sell and void through Caddy"
# The e2e suite signs in as this owner too when it runs next (E2E_OWNER_PASSWORD).
password=${E2E_OWNER_PASSWORD:-"Smoke-$(tr -dc 'A-Za-z0-9' </dev/urandom | head -c 16 || true)"}
compose exec -T -e POS_OWNER_PASSWORD="$password" app \
  python manage.py create_owner --username owner >/dev/null
api GET /api/auth/csrf >/dev/null
api POST /api/auth/login "{\"identifier\": \"owner\", \"password\": \"$password\"}" >/dev/null

items() { jq 'if type == "object" and has("results") then .results else . end'; }
unit=$(api GET /api/units | items | jq '.[] | select(.code == "piece") | .id')
register=$(api GET /api/registers | items | jq '.[0].id')
product=$(api POST /api/products "{\"sku\": \"SMOKE1\", \"name\": \"Smoke test soap\",
  \"unit\": $unit, \"retail_price\": \"1150\", \"last_cost\": \"800\",
  \"tax_category\": \"standard\"}" | jq .id)
api POST /api/inventory/opening-stock "{\"product\": $product, \"qty\": \"10\"}" >/dev/null
api POST /api/register-sessions "{\"register\": $register, \"opening_float\": \"50000\"}" >/dev/null

sell() { # QTY TOTAL
  api POST /api/sales/checkout "{\"idempotency_key\": \"$(cat /proc/sys/kernel/random/uuid)\",
    \"lines\": [{\"product\": $product, \"qty\": \"$1\"}],
    \"payments\": [{\"method\": \"cash\", \"tendered\": \"5000\"}],
    \"expected_total\": \"$2\"}" | jq .id
}
sell 2 2300.00 >/dev/null
voided=$(sell 1 1150.00)
api POST "/api/sales/$voided/void" '{"reason": "Smoke test"}' >/dev/null

# Close the till so it is free for whatever runs next.
session=$(api GET /api/register-sessions/current | jq .id)
expected=$(api GET "/api/register-sessions/$session/x-report" | jq -r .expected_cash)
api POST "/api/register-sessions/$session/close" "{\"counted_cash\": \"$expected\"}" >/dev/null
echo "OK: 2 sales made through HTTPS, 1 voided, till closed"
