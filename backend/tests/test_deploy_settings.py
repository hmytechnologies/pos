"""Production settings (M18, NFR-003): with the environment deploy/docker-compose.yml
gives the app, `check --deploy` passes, and HTTPS is enforced everywhere but the health
check the container calls over plain HTTP."""

import os
import secrets
import subprocess
import sys
from pathlib import Path

import pytest
from django.test import Client, override_settings

BACKEND = Path(__file__).resolve().parent.parent

PRODUCTION_ENV = {
    "DJANGO_DEBUG": "0",
    "DJANGO_SECRET_KEY": secrets.token_urlsafe(48),
    "DJANGO_ALLOWED_HOSTS": "pos.example.com,localhost",
    "DJANGO_CSRF_TRUSTED_ORIGINS": "https://pos.example.com",
    "POSTGRES_PASSWORD": "not-used-by-check",
}


def manage(*args: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "manage.py", *args],
        cwd=BACKEND,
        env={**os.environ, **env},
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_check_deploy_passes_with_production_env():
    result = manage("check", "--deploy", "--fail-level", "WARNING", env=PRODUCTION_ENV)
    assert result.returncode == 0, result.stderr


def test_check_deploy_fails_in_debug():
    """Proves the check above can fail: the dev settings do not pass it."""
    env = {**PRODUCTION_ENV, "DJANGO_DEBUG": "1"}
    result = manage("check", "--deploy", "--fail-level", "WARNING", env=env)
    assert result.returncode != 0
    assert "security.W018" in result.stderr  # DEBUG on


@pytest.mark.django_db
@override_settings(SECURE_SSL_REDIRECT=True)
def test_plain_http_redirects_except_the_health_check():
    c = Client()
    resp = c.get("/api/auth/me")
    assert resp.status_code == 301
    assert resp["Location"].startswith("https://")
    assert c.get("/api/health").status_code == 200
    # Behind Caddy the request arrives as HTTPS and is not redirected.
    assert c.get("/api/auth/me", headers={"x-forwarded-proto": "https"}).status_code == 401
