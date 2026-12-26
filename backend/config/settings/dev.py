"""Local development settings.

Never use this settings module in production.
"""
from django.core.management.utils import get_random_secret_key

from .base import *  # noqa: F401,F403

DEBUG = env.bool("DJANGO_DEBUG", default=True)  # noqa: F405

if not SECRET_KEY:  # noqa: F405
    # Ephemeral key for local dev only — sessions reset on restart if unset.
    SECRET_KEY = get_random_secret_key()

ALLOWED_HOSTS = env.list(  # noqa: F405
    "DJANGO_ALLOWED_HOSTS",
    default=["localhost", "127.0.0.1", "testserver"],
)
CSRF_TRUSTED_ORIGINS = env.list(  # noqa: F405
    "CSRF_TRUSTED_ORIGINS",
    default=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:8080"],
)

SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False

# Allow browsable API only in explicit local development
REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"] = [  # noqa: F405
    "rest_framework.renderers.JSONRenderer",
    "rest_framework.renderers.BrowsableAPIRenderer",
]

# Optional local fallback when PostgreSQL is unavailable on dev workstation
if env.bool("USE_SQLITE_DEV", default=False):  # noqa: F405
    DATABASES["default"] = {  # noqa: F405
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "dev_local.sqlite3",  # noqa: F405
    }
    CACHES["default"] = {  # noqa: F405
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "scerp-dev",
    }
