"""
Django settings for spend_sense_project.

All secrets and environment-specific values come from environment variables
(optionally loaded from backend/.env). See .env.example for the full list.
"""
import os
from datetime import timedelta
from pathlib import Path
from urllib.parse import unquote, urlparse

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list:
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


# --- Core -------------------------------------------------------------------

DEBUG = env_bool("DEBUG", False)

SECRET_KEY = os.environ.get("SECRET_KEY")
if not SECRET_KEY:
    if DEBUG:
        # Local development only. Never used when DEBUG is off.
        SECRET_KEY = "dev-only-insecure-key-change-me"
    else:
        raise ImproperlyConfigured("SECRET_KEY environment variable is required when DEBUG is off.")

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", "localhost,127.0.0.1")

# OpenAI client reads OPENAI_API_KEY from the environment by itself.
# Fail early with a clear message instead of at the first chat request.
if not os.environ.get("OPENAI_API_KEY") and not env_bool("ALLOW_MISSING_OPENAI_KEY", False):
    raise ImproperlyConfigured(
        "OPENAI_API_KEY environment variable is required "
        "(set ALLOW_MISSING_OPENAI_KEY=1 to skip this check, e.g. for tests)."
    )


# How long the app waits for the answer to a follow-up question such as
# "How much did the coffee cost?" before forgetting it.
PENDING_ENTRY_TTL_MINUTES = int(os.environ.get("PENDING_ENTRY_TTL_MINUTES", "10"))

# Model used by every AI step. Models get retired, so keep this configurable.
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-6.1-terra")
OPENAI_TIMEOUT_SECONDS = float(os.environ.get("OPENAI_TIMEOUT_SECONDS", "20"))
OPENAI_MAX_RETRIES = int(os.environ.get("OPENAI_MAX_RETRIES", "2"))


# --- Apps -------------------------------------------------------------------

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third party
    "corsheaders",
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",  # needed for logout
    # Project
    "chat",
    "records",
    "semantic",
    "users",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",  # must be as high as possible
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "spend_sense_project.urls"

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

WSGI_APPLICATION = "spend_sense_project.wsgi.application"
ASGI_APPLICATION = "spend_sense_project.asgi.application"


# --- Database ---------------------------------------------------------------
# DATABASE_URL=postgres://user:password@localhost:5432/spend_sense
# (sqlite:///path/to/db.sqlite3 is also accepted for quick local runs)

def database_from_url(url: str) -> dict:
    parsed = urlparse(url)
    if parsed.scheme in {"postgres", "postgresql"}:
        return {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": unquote(parsed.path.lstrip("/")),
            "USER": unquote(parsed.username or ""),
            "PASSWORD": unquote(parsed.password or ""),
            "HOST": parsed.hostname or "localhost",
            "PORT": str(parsed.port or 5432),
        }
    if parsed.scheme == "sqlite":
        # sqlite:///db.sqlite3 is relative to backend/; sqlite:////abs/path.db is absolute.
        name = unquote(parsed.path[1:]) or "db.sqlite3"
        return {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / name}
    raise ImproperlyConfigured(f"Unsupported DATABASE_URL scheme: {parsed.scheme!r}")


_database_url = os.environ.get("DATABASE_URL")
if not _database_url:
    raise ImproperlyConfigured("DATABASE_URL environment variable is required.")

DATABASES = {"default": database_from_url(_database_url)}


# --- Auth / DRF / JWT -------------------------------------------------------

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    # Scoped limits, applied by views that set `throttle_scope`.
    # Each chat message makes several paid OpenAI calls, so it is limited per user.
    # Counters live in Django's cache (per-process by default; use Redis/Memcached
    # via CACHES if you run more than one server process).
    "DEFAULT_THROTTLE_RATES": {
        "chat": os.environ.get("THROTTLE_CHAT", "30/min"),
        "register": os.environ.get("THROTTLE_REGISTER", "10/hour"),
        "login": os.environ.get("THROTTLE_LOGIN", "10/min"),
        "records": os.environ.get("THROTTLE_RECORDS", "60/min"),
    },
    # Number of reverse proxies in front of Django. 0 = trust only the socket
    # address, so clients cannot dodge limits by faking X-Forwarded-For.
    "NUM_PROXIES": int(os.environ.get("NUM_PROXIES", "0")),
}

# The frontend stores the rotated refresh token returned by /api/auth/refresh/
# and logout blacklists the refresh token, so both rotation flags are on.
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=int(os.environ.get("JWT_ACCESS_MINUTES", "30"))),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=int(os.environ.get("JWT_REFRESH_DAYS", "7"))),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
}


# --- CORS / CSRF ------------------------------------------------------------

CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS", "")


# --- i18n -------------------------------------------------------------------

LANGUAGE_CODE = "en-us"
TIME_ZONE = os.environ.get("TIME_ZONE", "Asia/Kolkata")
USE_I18N = True
USE_TZ = True


# --- Static files -----------------------------------------------------------

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# --- Logging ----------------------------------------------------------------

from .logging_config import LOGGING  # noqa: E402,F401
