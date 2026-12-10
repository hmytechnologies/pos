#!/usr/bin/env bash
# Restart policy test (M18, NFR-006): kill gunicorn's master process the way a crash
# would, then check Docker restarted the app container and it is healthy again.
#
#   deploy/check-restart.sh
#
# The tills get errors for the few seconds the app is down; run it outside trading hours.
set -euo pipefail
cd "$(dirname "$0")"

container=$(docker compose ps -q app)
[[ -n $container ]] || { echo "The app is not running." >&2; exit 1; }
restarts() { docker inspect -f '{{.RestartCount}}' "$container"; }
before=$(restarts)

docker compose exec -T app sh -c 'kill -KILL "$(cat /tmp/gunicorn.pid)"'
for _ in $(seq 90); do
  state=$(docker inspect -f '{{.RestartCount}} {{.State.Health.Status}}' "$container")
  if [[ $state == "$((before + 1)) healthy" ]]; then
    echo "PASS: the app restarted after a crash (restart count $before -> $((before + 1))) and is healthy."
    exit 0
  fi
  sleep 2
done
echo "FAIL: after 3 minutes the app shows '$state' (restart count was $before)." >&2
exit 1
