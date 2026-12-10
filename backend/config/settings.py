"""Django settings. Configuration comes from environment variables."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Load KEY=VALUE lines from a local .env file without overriding real env vars."""
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip())


_load_dotenv(BASE_DIR.parent / ".env")


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None:
        raise RuntimeError(f"Missing required environment variable {name}")
    return value


DEBUG = env("DJANGO_DEBUG", "0") == "1"
SECRET_KEY = env("DJANGO_SECRET_KEY", "dev-only-insecure-key" if DEBUG else None)
ALLOWED_HOSTS = [h for h in env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h]

# Caddy terminates TLS and forwards plain HTTP; trust its header so CSRF origin checks work.
# Gunicorn is reachable only from Caddy (deploy/docker-compose.yml publishes no app port).
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
CSRF_TRUSTED_ORIGINS = [o for o in env("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o]

# Outside dev: HTTPS only (NFR-003). Caddy already redirects HTTP; Django redirects too
# in case a plain-HTTP request reaches it through the proxy. The container health check
# calls gunicorn directly over HTTP, so /api/health is exempt.
SECURE_SSL_REDIRECT = not DEBUG
SECURE_REDIRECT_EXEMPT = [r"^api/health$"]
SECURE_HSTS_SECONDS = 0 if DEBUG else 31_536_000
# HSTS stays on the POS host only: includeSubDomains and preload would force HTTPS on
# every subdomain of the store's domain, which is the domain owner's call (D24).
SILENCED_SYSTEM_CHECKS = ["security.W005", "security.W021"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "apps.core",
    "apps.accounts",
    "apps.store",
    "apps.tax",
    "apps.catalog",
    "apps.inventory",
    "apps.registers",
    "apps.sales",
    "apps.payments",
    "apps.fiscal",
    "apps.reports",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("POSTGRES_DB", "pos"),
        "USER": env("POSTGRES_USER", "pos"),
        "PASSWORD": env("POSTGRES_PASSWORD", "pos" if DEBUG else None),
        "HOST": env("POSTGRES_HOST", "localhost"),
        "PORT": env("POSTGRES_PORT", "5433"),
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en"
TIME_ZONE = "UTC"  # stored in UTC; "today" is computed in Africa/Dar_es_Salaam
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
# Product photos. runserver serves them in DEBUG; in production Caddy serves MEDIA_ROOT
# at /media/.
MEDIA_URL = "/media/"
MEDIA_ROOT = Path(env("DJANGO_MEDIA_ROOT", "") or BASE_DIR / "media")
AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = ["apps.accounts.backends.IdentifierBackend"]
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# D2: session cookie auth, 30-minute idle timeout, no background polling.
SESSION_COOKIE_AGE = 1800
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG

# Django's default logging prints nothing when DEBUG is off and mails errors to ADMINS,
# which is empty, so a 500 in production would leave no trace. Send it to stderr instead;
# Docker keeps the logs (rotated, see deploy/docker-compose.yml).
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
    "loggers": {"django": {"handlers": ["console"], "level": "WARNING", "propagate": False}},
}

REST_FRAMEWORK = {
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_AUTHENTICATION_CLASSES": ["apps.accounts.authentication.SessionAuth401"],
    # Fail closed: every view must declare its own permission class.
    "DEFAULT_PERMISSION_CLASSES": ["apps.accounts.drf_permissions.Undeclared"],
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Retail POS API",
    "VERSION": "0.1.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "ENUM_NAME_OVERRIDES": {
        "PermissionCodeEnum": "apps.accounts.permissions.PERMISSION_CODES",
        "RoleEnum": "apps.accounts.permissions.Role.choices",
        "TaxCategoryEnum": "apps.tax.models.TaxCategory.choices",
        # Kept as StatusEnum (its M4 name) so the generated client does not change.
        "StatusEnum": "apps.inventory.models.ReceiptStatus.choices",
        "SessionStatusEnum": "apps.registers.models.SessionStatus.choices",
        "SaleStatusEnum": "apps.sales.models.SaleStatus.choices",
        "FiscalStatusEnum": "apps.fiscal.models.FiscalStatus.choices",
        "PaymentMethodTypeEnum": "apps.store.models.PaymentMethod.Type",
        "ApprovalActionEnum": "apps.accounts.models.ApprovalAction.choices",
        "DiscountKindEnum": "apps.sales.pricing.DiscountKind.choices",
        "ApprovalProblemCodeEnum": "apps.sales.serializers.APPROVAL_PROBLEM_CODES",
    },
}
