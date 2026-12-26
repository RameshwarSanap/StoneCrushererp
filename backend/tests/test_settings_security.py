"""Tests verifying baseline security settings in Django config."""
from django.conf import settings


def test_argon2_is_primary_hasher_in_base_settings():
    from config.settings import base

    assert base.PASSWORD_HASHERS[0] == "django.contrib.auth.hashers.Argon2PasswordHasher"
    assert base.SESSION_COOKIE_HTTPONLY is True
    assert base.SESSION_COOKIE_SAMESITE == "Lax"
    assert base.USE_TZ is True
    assert base.TIME_ZONE == "Asia/Kolkata"
    assert base.DEFAULT_CURRENCY == "INR"


def test_drf_deny_by_default():
    assert (
        "rest_framework.permissions.IsAuthenticated"
        in settings.REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"]
    )
    assert (
        "rest_framework.authentication.SessionAuthentication"
        in settings.REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"]
    )
    assert settings.REST_FRAMEWORK["COERCE_DECIMAL_TO_STRING"] is True
