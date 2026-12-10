#!/usr/bin/env bash
# Deploy or upgrade the POS on this server. Run as root from a checkout of the repository.
#
#   deploy/deploy.sh pos.example.com   first run on a fresh Ubuntu server: installs Docker,
#                                      writes deploy/.env with fresh secrets, starts the stack
#   deploy/deploy.sh                   upgrade after `git pull`: rebuild, back up, migrate
#
# Run upgrades outside trading hours: the app stops while the database migrates.
set -euo pipefail
cd "$(dirname "$0")"

if [[ $(id -u) -ne 0 ]]; then
  echo "Run as root (it installs packages and the backup cron job)." >&2
  exit 1
fi

missing=()
command -v docker >/dev/null || missing+=(docker.io)
docker compose version >/dev/null 2>&1 || missing+=(docker-compose-v2)
command -v rclone >/dev/null || missing+=(rclone)
command -v cron >/dev/null || missing+=(cron)
if ((${#missing[@]})); then
  echo "Installing ${missing[*]}"
  apt-get update -q
  DEBIAN_FRONTEND=noninteractive apt-get install -yq "${missing[@]}"
  systemctl enable --now docker cron 2>/dev/null || true
fi

secret() { tr -dc 'A-Za-z0-9' </dev/urandom | head -c "$1" || true; }

if [[ ! -f .env ]]; then
  domain=${1:-}
  if [[ ! $domain =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]]; then
    echo "First run: deploy/deploy.sh <domain>, e.g. deploy/deploy.sh pos.example.com" >&2
    exit 1
  fi
  (
    umask 077
    sed -e "s|^POS_DOMAIN=.*|POS_DOMAIN=$domain|" \
      -e "s|^DJANGO_SECRET_KEY=.*|DJANGO_SECRET_KEY=$(secret 64)|" \
      -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(secret 32)|" \
      .env.example >.env
  )
  echo "Wrote deploy/.env for $domain"
fi
set -a
. ./.env
set +a

docker compose build --pull
docker compose up -d --wait db
has_schema=$(docker compose exec -T db psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
  "SELECT to_regclass('public.django_migrations') IS NOT NULL")
if [[ $has_schema == t ]]; then
  # An upgrade: no sales while the schema changes, and a dump to roll back to.
  docker compose stop app
  echo "Backed up to $(./backup.sh --local)"
fi
docker compose run --rm app python manage.py migrate --noinput
docker compose up -d --wait --remove-orphans

# Nightly backup at 23:00 UTC = 02:00 EAT, after the store has closed.
cat >/etc/cron.d/pos-backup <<EOF
# Written by $PWD/deploy.sh
0 23 * * * root $PWD/backup.sh >>/var/log/pos-backup.log 2>&1
EOF
chmod 644 /etc/cron.d/pos-backup

echo
echo "The POS is running at https://$POS_DOMAIN"
if [[ $has_schema != t ]]; then
  cat <<EOF
Next steps (deploy/README.md):
  docker compose -f $PWD/docker-compose.yml exec app python manage.py create_owner --username owner
  docker compose -f $PWD/docker-compose.yml exec app python manage.py add_register --code TILL2 --name "Till 2"   (a second till; TILL1 exists)
  rclone config, then set BACKUP_RCLONE_REMOTE in $PWD/.env
EOF
fi
