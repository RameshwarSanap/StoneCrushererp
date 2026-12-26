"""Test settings.

Uses PostgreSQL when POSTGRES_HOST/USE_POSTGRES_TESTS=1 is configured (CI / Docker).
Falls back to isolated in-memory SQLite ONLY for unit tests that do not require
PostgreSQL-specific constraints or row-level concurrency locks.
"""
import os

from django.core.management.utils import get_random_secret_key

from .base import *  # noqa: F401,F403

DEBUG = False
SECRET_KEY = get_random_secret_key()
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]

SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False

# Faster password hashing strictly for automated tests
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]

USE_POSTGRES = os.environ.get("USE_POSTGRES_TESTS", "0") == "1"

if not USE_POSTGRES:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": ":memory:",
        }
    }

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "scerp-test",
    }
}

CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True

# Disable throttling in general unit tests unless explicitly overridden per test
REST_FRAMEWORK["DEFAULT_THROTTLE_CLASSES"] = []  # noqa: F405
