"""Tests for sensitive data scrubbing, scoped cache keys, and decimal rounding."""
import json
import logging
from decimal import Decimal

import pytest

from common.cache import build_scoped_cache_key
from common.constants import round_money, round_qty, round_rate
from common.logging import JSONLogFormatter, SensitiveDataFilter, scrub_value


def test_scrub_value_redacts_sensitive_keys():
    data = {
        "username": "owner",
        "password": "super-secret-value",
        "nested": {"csrf_token": "abc123", "sessionid": "xyz789", "ok": "visible"},
    }
    cleaned = scrub_value(data)
    assert cleaned["username"] == "owner"
    assert cleaned["password"] == "[REDACTED]"
    assert cleaned["nested"]["csrf_token"] == "[REDACTED]"
    assert cleaned["nested"]["sessionid"] == "[REDACTED]"
    assert cleaned["nested"]["ok"] == "visible"


def test_log_filter_redacts_inline_secrets():
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="login failed password=MySecretPassword token=abc123",
        args=(),
        exc_info=None,
    )
    f = SensitiveDataFilter()
    assert f.filter(record) is True
    assert "MySecretPassword" not in record.msg
    assert "abc123" not in record.msg
    assert "[REDACTED]" in record.msg


def test_json_formatter_outputs_valid_json():
    record = logging.LogRecord(
        name="stonecrusher.http",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="http_request",
        args=(),
        exc_info=None,
    )
    record.status_code = 200
    formatted = JSONLogFormatter().format(record)
    parsed = json.loads(formatted)
    assert parsed["level"] == "INFO"
    assert parsed["status_code"] == 200


def test_scoped_cache_key_isolates_orgs_and_plants():
    k1 = build_scoped_cache_key(
        organization_id="org-1", plant_id="plant-a", namespace="dash", key="today"
    )
    k2 = build_scoped_cache_key(
        organization_id="org-2", plant_id="plant-a", namespace="dash", key="today"
    )
    k3 = build_scoped_cache_key(
        organization_id="org-1", plant_id="plant-b", namespace="dash", key="today"
    )
    assert k1 != k2
    assert k1 != k3
    assert k2 != k3
    with pytest.raises(ValueError):
        build_scoped_cache_key(organization_id="", namespace="dash", key="today")


def test_decimal_rounding_helpers():
    assert round_money(Decimal("100.005")) == Decimal("100.01")
    assert round_qty(Decimal("120.1234")) == Decimal("120.123")
    assert round_rate(Decimal("94.87567")) == Decimal("94.8757")
