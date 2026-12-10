# syntax=docker/dockerfile:1
# Production images, built from the repository root by deploy/docker-compose.yml:
#   app  gunicorn + Django (the API, admin and Swagger UI)
#   web  Caddy with the built SPA and Django's static files

FROM python:3.12-slim AS app
COPY --from=ghcr.io/astral-sh/uv:0.10.0 /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/ ./
RUN DJANGO_SECRET_KEY=build-only POSTGRES_PASSWORD=build-only \
    python manage.py collectstatic --noinput
# Product photos live on the `media` volume, shared read-only with Caddy.
RUN useradd --system --uid 1000 --home-dir /app pos \
    && mkdir -p /srv/media && chown pos:pos /srv/media
USER pos
EXPOSE 8000
# 3 workers serve 1-2 tills with room for the back office. The app port is reachable only
# from Caddy, so gunicorn may trust its X-Forwarded-* headers. The pid file lets
# deploy/check-restart.sh kill the master to prove the restart policy.
CMD ["gunicorn", "config.wsgi", "--bind", "0.0.0.0:8000", "--workers", "3", \
     "--timeout", "60", "--forwarded-allow-ips", "*", "--access-logfile", "-", \
     "--pid", "/tmp/gunicorn.pid"]


FROM oven/bun:1.2 AS spa
WORKDIR /src/frontend
COPY frontend/package.json frontend/bun.lock ./
RUN bun install --frozen-lockfile
COPY frontend/ ./
RUN bun run build


FROM caddy:2 AS web
COPY deploy/Caddyfile /etc/caddy/Caddyfile
COPY --from=spa /src/frontend/dist /srv/spa
COPY --from=app /app/staticfiles /srv/static
