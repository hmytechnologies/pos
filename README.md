# Retail POS

Web point-of-sale for a single retail store in Zanzibar: checkout, stock, cash register and daily reports, with a data model ready for ZRA and TRA fiscalization.

- Requirements: [`PRD.md`](PRD.md)
- Release 1 spec and milestones: [`SPEC.md`](SPEC.md)
- Decisions: [`docs/DECISIONS.md`](docs/DECISIONS.md)
- Conventions: [`docs/CONVENTIONS.md`](docs/CONVENTIONS.md)

## Getting started
### Backend (`backend/`, needs uv and Docker)
```
cp .env.example .env
docker compose -f docker-compose.dev.yml up -d --wait   # Postgres 16 on 127.0.0.1:5433
cd backend
uv sync                                    # install
uv run python manage.py migrate
uv run python manage.py runserver          # run; Swagger UI at /api/docs
uv run pytest                              # test (one file: uv run pytest tests/test_health.py)
uv run mypy .                              # typecheck
uv run ruff check . && uv run ruff format --check .   # lint
./scripts/schema.sh                        # regenerate ../openapi.yaml
./scripts/schema.sh --check                # fail if openapi.yaml is stale
```

### Frontend (`frontend/`, needs bun)
React + TypeScript + Tailwind on Vite, with TanStack Router (file-based routes in `src/routes/`), TanStack Query and axios. Code is grouped by feature in `src/features/<feature>/`.
```
cd frontend
bun install                                # install
bun run dev                                # run on :5173; proxies /api to Django on :8000 (override with API_URL=...)
bun run test                               # unit tests (vitest)
bun run typecheck                          # tsc --noEmit
bun run lint                               # eslint
bun run api:gen                            # regenerate src/lib/api-schema.d.ts from ../openapi.yaml
bun run api:check                          # fail if the generated API types are stale
```

### Production (`deploy/`)
Docker Compose on one Ubuntu VPS: Caddy (HTTPS), gunicorn/Django and Postgres, with nightly off-site backups. See [`deploy/README.md`](deploy/README.md).
```
deploy/deploy.sh pos.example.com           # first deploy, as root; later upgrades: deploy/deploy.sh
deploy/restore-test.sh 2026-12-10          # restore a fresh backup and reconcile that day's sales
cd backend && uv run pytest tests/test_nfr_performance.py -s   # NFR-001 with 10,000 products and 20,000 sales
```

### End-to-end (`e2e/`, needs the backend running)
```
cd e2e
bun install && bunx playwright install chromium
bun run test                               # starts the Vite dev server itself
E2E_BASE_URL=https://localhost:8443 bun run test   # against a production stack (deploy/README.md); starts nothing
```
The tests sign in as `E2E_OWNER` / `E2E_OWNER_PASSWORD` (default `owner` / `owner-pass-1234`); create it with `manage.py create_owner`. CI runs the whole suite on Chromium against the production build in the `deploy` workflow.
