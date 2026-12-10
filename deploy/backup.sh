#!/usr/bin/env bash
# Back up the database (pg_dump, custom format) and the product photos, then copy both
# off-site with rclone (NFR-005). Files older than BACKUP_KEEP_DAYS are deleted here and
# off-site. Cron runs this nightly (deploy.sh installs /etc/cron.d/pos-backup).
#
#   deploy/backup.sh           full backup; fails if the off-site copy is not configured
#   deploy/backup.sh --local   this server only (deploy.sh, restore-test.sh)
#
# Prints the dump's path on stdout; everything else goes to stderr.
set -euo pipefail
cd "$(dirname "$0")"
set -a
. ./.env
set +a

dir=${BACKUP_DIR:-/var/backups/pos}
keep=${BACKUP_KEEP_DAYS:-30}
stamp=$(date -u +%Y%m%dT%H%M%SZ)
dump="$dir/pos-$stamp.dump"
media="$dir/media-$stamp.tar.gz"
log() { echo "$(date -u +%FT%TZ) $*" >&2; }

mkdir -p "$dir"
chmod 700 "$dir"
umask 077
trap 'rm -f "$dump.part" "$media.part"' EXIT

docker compose exec -T db pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc >"$dump.part"
# Read the whole archive back (every data block, not just the table of contents), so a
# truncated or corrupt dump fails here rather than on the day it is needed.
docker compose exec -T db pg_restore -f /dev/null <"$dump.part"
mv "$dump.part" "$dump"
docker compose run --rm --no-deps -T app tar -C /srv/media -czf - . >"$media.part"
mv "$media.part" "$media"
log "Backed up $(du -h "$dump" | cut -f1) database to $dump and photos to $media"

find "$dir" -maxdepth 1 -type f \( -name 'pos-*.dump' -o -name 'media-*.tar.gz' \) \
  -mtime "+$((keep - 1))" -delete

if [[ ${1:-} != --local ]]; then
  if [[ -z ${BACKUP_RCLONE_REMOTE:-} ]]; then
    log "BACKUP_RCLONE_REMOTE is not set in deploy/.env: this backup is on this server only."
    exit 1
  fi
  remote=${BACKUP_RCLONE_REMOTE%/}
  [[ $remote == *: ]] || remote+=/ # "pos-backups:" or "b2:bucket/pos"
  rclone copyto "$dump" "$remote$(basename "$dump")"
  rclone copyto "$media" "$remote$(basename "$media")"
  rclone delete "$BACKUP_RCLONE_REMOTE" --min-age "${keep}d" \
    --include 'pos-*.dump' --include 'media-*.tar.gz'
  log "Copied off-site to $BACKUP_RCLONE_REMOTE"
fi

echo "$dump"
