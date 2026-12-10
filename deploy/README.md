# Deploying the POS

One Ubuntu VPS runs the whole system with Docker Compose (D11, D24):

- **web:** Caddy. It gets the TLS certificate, redirects HTTP to HTTPS, serves the SPA, Django's static files and product photos, and proxies `/api` and `/admin` to the app.
- **app:** gunicorn running Django.
- **db:** PostgreSQL 16.

Only Caddy publishes ports (80 and 443). Every service restarts on its own after a crash or a reboot (`restart: unless-stopped`).

| File | What it does |
| --- | --- |
| `deploy.sh` | First install and every upgrade |
| `backup.sh` | Nightly database dump and photo archive, copied off-site |
| `restore.sh` | Restores a backup into a stack |
| `restore-test.sh` | Proves a backup restores and the day's sales reconcile |
| `check-restart.sh` | Proves the app comes back after a crash |
| `docker-compose.yml`, `Dockerfile`, `Caddyfile` | The stack |
| `.env.example` | Settings; `deploy.sh` copies it to `deploy/.env` |

Run every command below as root on the server, from the checkout. Commands of the form `docker compose …` run from the `deploy/` directory.

## 1. Before the first deploy
1. **Server:** Ubuntu 24.04 LTS with at least 2 GB RAM and 20 GB disk.
2. **Firewall:** open only 22, 80 and 443, for example `ufw allow OpenSSH && ufw allow 80,443/tcp && ufw allow 443/udp && ufw enable`.
3. **DNS:** an A record for the POS domain, e.g. `pos.example.com`, pointing at the server. Caddy needs it to get the certificate.
4. **Code:** check out the repository on the server: `git clone git@github.com:hmytechnologies/pos.git /opt/pos`. A read-only deploy key is enough.

## 2. Deploy (one command)
```
/opt/pos/deploy/deploy.sh pos.example.com
```
On a fresh server, `deploy.sh`:
1. Installs Docker, the Compose plugin, rclone and cron if they are missing.
2. Writes `deploy/.env` with the domain and a random secret key and database password. The file is readable only by root.
3. Builds the images, starts Postgres, runs the migrations and starts the stack. The migrations seed tax rates, units, payment methods and till `TILL1`.
4. Installs the nightly backup in `/etc/cron.d/pos-backup`, at 23:00 UTC (02:00 EAT).

Then:
```
cd /opt/pos/deploy
docker compose exec app python manage.py create_owner --username owner      # prompts for a password
docker compose exec app python manage.py add_register --code TILL2 --name "Till 2"   # only for a second till
```
Then open `https://pos.example.com`, sign in as the owner and work through the setup checklist on the dashboard.

## 3. Off-site backups
The dumps hold password hashes, live sessions, buyers' TINs and every sale, so they are encrypted before they leave the server:
1. Run `rclone config` and add a remote for the off-site store. Any rclone backend works: Backblaze B2, S3, Google Drive, or SFTP to another machine. Use a bucket or folder that holds nothing else, because files older than 30 days there are deleted.
2. Add a second remote of type `crypt` that wraps the first, e.g. `pos-backups` wrapping `b2:mmanga-pos-backups/pos`, with a generated password. Keep `/root/.config/rclone/rclone.conf`, or at least the crypt passwords, somewhere safe off the server. Without them the backups cannot be read.
3. Set the crypt remote in `deploy/.env`, for example `BACKUP_RCLONE_REMOTE=pos-backups:`.
4. Run `deploy/backup.sh` once by hand. It prints the dump's path. Check that the dump and `media-*.tar.gz` show up on the remote: `rclone ls "$BACKUP_RCLONE_REMOTE"`.

Every night `backup.sh` does the following:
- Dumps the database (`pg_dump -Fc`) and reads the whole dump back to check it.
- Archives the product photos.
- Copies both off-site.
- Deletes copies older than `BACKUP_KEEP_DAYS` (30), on the server and off-site.

The log is `/var/log/pos-backup.log`. Without `BACKUP_RCLONE_REMOTE` the backup stays on the server, and the job fails, so the log shows the problem.

## 4. Restore
Restoring a backup **replaces** the database. To restore the live system, for example after a server loss:
```
# on a new server: deploy as in section 2 first, restore rclone.conf, then fetch the backup
rclone copy "pos-backups:pos-20261210T230000Z.dump" /var/backups/pos/
rclone copy "pos-backups:media-20261210T230000Z.tar.gz" /var/backups/pos/
/opt/pos/deploy/restore.sh /var/backups/pos/pos-20261210T230000Z.dump /var/backups/pos/media-20261210T230000Z.tar.gz
```
`restore.sh` asks for confirmation, then:
1. Stops the app.
2. Backs up the current database.
3. Restores the dump into a side database in a single transaction.
4. Only once that succeeds, swaps the side database in for the current one. A bad dump changes nothing.
5. Replaces the photos, again only once the archive has unpacked.
6. Starts the app again.

It works the same into an empty database; no manual steps are needed. Sales made after the backup are lost, so check the last sale number on the sales screen against the paper trail.

## 5. Restore test (before go-live, then monthly)
```
/opt/pos/deploy/restore-test.sh 2026-12-10        # an EAT day that has sales
```
The test:
1. Takes a fresh backup.
2. Restores it into a throwaway stack (`pos-restoretest`, no published ports).
3. Runs `manage.py reconcile_day` on the live system and on the copy.

`reconcile_day` prints the day's daily summary, the sales detail count and net, a digest of every sale and its payments, the payment totals, and whether the stock ledger balances. It fails if the daily summary, the sales detail and the payment totals disagree, or if any stock balance differs from its movements. The test passes only when the restored day matches the live day exactly. It deletes the throwaway stack at the end.

Record the output and the date in the release notes (NFR-005).

## 6. Upgrade
Outside trading hours:
```
cd /opt/pos && git pull && deploy/deploy.sh
```
`deploy.sh`:
1. Rebuilds the images.
2. Stops the app.
3. Takes a local backup and prints its path.
4. Runs the migrations and starts the new version.

**Roll back:** rebuild the previous version before restoring, so the old schema never runs under the new code:
```
git checkout <previous commit> && (cd deploy && docker compose build)
deploy/restore.sh <the backup deploy.sh printed> && deploy/deploy.sh
```

## 7. Checks after deploying
- **HTTPS:** `curl -sI http://pos.example.com` answers with a redirect to `https://`. `curl -sI https://pos.example.com` shows `strict-transport-security`.
- **Health:** `curl -s https://pos.example.com/api/health` returns `{"status":"ok","database":"up"}`.
- **Django settings:** `docker compose exec app python manage.py check --deploy --fail-level WARNING` passes.
- **Restart policy:** `deploy/check-restart.sh` kills gunicorn the way a crash would and waits for Docker to restart the app and report it healthy.
- **Logs:** `docker compose logs -f app web`. Logs rotate at 5 × 10 MB per service.

## Testing the stack on a laptop
Use a domain of `localhost`, which gets Caddy's own certificate, and free ports. Pass `-k` to curl:
```
cp deploy/.env.example deploy/.env
# set POS_DOMAIN=localhost, a DJANGO_SECRET_KEY of 50+ characters, POSTGRES_PASSWORD,
# HTTP_PORT=8080, HTTPS_PORT=8443 and BACKUP_DIR=/tmp/pos-backups
cd deploy && docker compose up -d --build --wait
docker compose run --rm app python manage.py migrate
curl -k https://localhost:8443/api/health
```
To run the e2e suite against this production build:
```
docker compose exec -e POS_OWNER_PASSWORD=owner-pass-1234 app python manage.py create_owner --username owner
cd ../e2e && E2E_BASE_URL=https://localhost:8443 bunx playwright test
```

## Browser check on Edge (before go-live)
CI runs the e2e suite on Chromium. Run it once by hand on Edge on the store's Windows PC, with the store's scanner and printer, against the staging server:
1. Sign in, open the register, scan three products with the scanner, and pay in cash. The receipt prints on the 80mm printer and reads "NOT A FISCAL RECEIPT".
2. Void that sale with a manager PIN, then close the register and print the closing summary.
3. Record the Edge version, the scanner and printer models (OQ-08) and the results in the release notes.
