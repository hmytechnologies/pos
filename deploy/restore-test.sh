#!/usr/bin/env bash
# Restore test (NFR-005, M18): back up the live database, restore the backup into a
# throwaway copy of the stack, and check that the day's sales there reconcile with the
# daily summary and match the live system exactly (`manage.py reconcile_day`).
#
#   deploy/restore-test.sh [YYYY-MM-DD]   EAT day to compare (default: today)
#
# Pick a day with sales, and run it when the tills are quiet. The copy is the
# `pos-restoretest` stack, with no published ports; it is deleted at the end.
set -euo pipefail
cd "$(dirname "$0")"
test_project=pos-restoretest
args=()
[[ -n ${1:-} ]] && args=(--date "$1")

reconcile() { docker compose -p "$1" exec -T app python manage.py reconcile_day "${args[@]}"; }

live_before=$(reconcile pos-prod)
dump=$(./backup.sh --local)
stamp=$(basename "$dump" .dump)
media="$(dirname "$dump")/media-${stamp#pos-}.tar.gz"
live_after=$(reconcile pos-prod)
if [[ $live_before != "$live_after" ]]; then
  echo "Sales changed while the backup ran; run the test again when the tills are quiet." >&2
  exit 1
fi

trap 'docker compose -p "$test_project" down --volumes --remove-orphans >/dev/null 2>&1' EXIT
COMPOSE_PROJECT_NAME=$test_project POS_RESTORE_YES=1 ./restore.sh "$dump" "$media"
restored=$(reconcile "$test_project")

if diff <(echo "$live_after") <(echo "$restored"); then
  echo "$live_after"
  echo "PASS: the restored copy of $dump reconciles and matches the live day." >&2
else
  echo "FAIL: the restored day differs from the live day (diff above)." >&2
  exit 1
fi
