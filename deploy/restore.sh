#!/usr/bin/env bash
# Restore a backup into this deployment, replacing its database (and photos, if given).
#
#   deploy/restore.sh /var/backups/pos/pos-20261210T230000Z.dump [media-....tar.gz]
#
# Works on an empty database as well as a live one. A live database is backed up first,
# and stays in place until the dump has restored completely: a bad dump changes nothing.
# The app is stopped during the restore and started again after. Asks for confirmation
# unless POS_RESTORE_YES=1. COMPOSE_PROJECT_NAME picks the stack (default: pos-prod,
# the live one); restore-test.sh uses it to restore into a throwaway copy.
set -euo pipefail
dump=$(realpath "${1:?Usage: deploy/restore.sh <dump> [media archive]}")
media=${2:+$(realpath "$2")}
cd "$(dirname "$0")"
set -a
. ./.env
set +a
project=${COMPOSE_PROJECT_NAME:-pos-prod}
staging="${POSTGRES_DB}_restore"

if [[ ${POS_RESTORE_YES:-} != 1 ]]; then
  read -rp "Replace database '$POSTGRES_DB' of stack '$project' with $dump? Type yes: " answer
  [[ $answer == yes ]] || exit 1
fi

psql() { docker compose exec -T db psql -U "$POSTGRES_USER" -d postgres -q -v ON_ERROR_STOP=1 "$@"; }

docker compose up -d --wait db
docker compose stop app
# If anything below fails the database is unchanged, so bring the app back either way.
trap 'docker compose up -d app >/dev/null 2>&1' EXIT
has_schema=$(docker compose exec -T db psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
  "SELECT to_regclass('public.django_migrations') IS NOT NULL" 2>/dev/null || true)
if [[ $has_schema == t ]]; then
  echo "Backed up the current database to $(./backup.sh --local)" >&2
fi

# Restore into a side database; the current one is replaced only once this succeeds.
# Triggers and constraints are restored after the data, so the immutability triggers
# do not refuse the restored rows.
psql -c "DROP DATABASE IF EXISTS \"$staging\" WITH (FORCE)" -c "CREATE DATABASE \"$staging\""
docker compose exec -T db pg_restore -U "$POSTGRES_USER" -d "$staging" \
  --no-owner --exit-on-error --single-transaction <"$dump"
psql -c "DROP DATABASE IF EXISTS \"$POSTGRES_DB\" WITH (FORCE)" \
  -c "ALTER DATABASE \"$staging\" RENAME TO \"$POSTGRES_DB\""

if [[ -n $media ]]; then
  # Unpack beside the current photos and swap only once the archive has unpacked.
  docker compose run --rm --no-deps -T app sh -euc '
    cd /srv/media
    rm -rf .restore && mkdir .restore && tar -C .restore -xzf -
    find . -mindepth 1 -maxdepth 1 ! -name .restore -exec rm -rf {} +
    find .restore -mindepth 1 -maxdepth 1 -exec mv -t . {} +
    rmdir .restore' <"$media"
fi
docker compose up -d --wait app
echo "Restored $dump into stack '$project'." >&2
