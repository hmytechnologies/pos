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

Frontend commands are added by the frontend side of M0.
