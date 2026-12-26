"""Structured JSON logging with correlation IDs and sensitive-data scrubbing."""
import contextvars
import json
import logging
import re
from datetime import UTC, datetime

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="")

SENSITIVE_KEY_PATTERN = re.compile(
    r"(password|passwd|secret|token|cookie|authorization|csrf|sessionid|api[_-]?key|totp|otp|recovery)",
    re.IGNORECASE,
)

# Scrub inline key=value or "key": "value" patterns inside log messages
INLINE_SECRET_PATTERN = re.compile(
    r'(?i)(["\']?(?:password|secret|token|authorization|cookie|csrftoken|sessionid|api_key)["\']?\s*[:=]\s*)(["\']?)[^"\',\s}&]+(\2)'
)


def scrub_value(obj: object) -> object:
    """Recursively redact sensitive keys from dicts/lists before logging."""
    if isinstance(obj, dict):
        return {
            k: "[REDACTED]" if SENSITIVE_KEY_PATTERN.search(str(k)) else scrub_value(v)
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [scrub_value(item) for item in obj]
    if isinstance(obj, str):
        return INLINE_SECRET_PATTERN.sub(r"\1\2[REDACTED]\3", obj)
    return obj


class SensitiveDataFilter(logging.Filter):
    """Filter that scrubs secrets from log messages and extra fields."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = INLINE_SECRET_PATTERN.sub(r"\1\2[REDACTED]\3", record.msg)
        if isinstance(record.args, dict):
            record.args = scrub_value(record.args)  # type: ignore[assignment]
        elif isinstance(record.args, tuple):
            record.args = tuple(scrub_value(a) for a in record.args)
        return True


class JSONLogFormatter(logging.Formatter):
    """Outputs single-line JSON logs safe for log aggregation."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", None) or request_id_var.get() or None,
        }
        for attr in ("method", "path", "status_code", "duration_ms", "user_id", "org_id"):
            val = getattr(record, attr, None)
            if val is not None:
                payload[attr] = val

        if record.exc_info:
            payload["exc_type"] = record.exc_info[0].__name__ if record.exc_info[0] else None
        return json.dumps(scrub_value(payload), default=str)
