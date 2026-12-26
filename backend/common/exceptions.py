"""Consistent DRF error envelope hiding internal tracebacks and SQL details."""
import logging

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler

from .logging import request_id_var

logger = logging.getLogger("stonecrusher.errors")


def _error_code_for_status(http_status: int) -> str:
    mapping = {
        400: "validation_error",
        401: "authentication_required",
        403: "permission_denied",
        404: "not_found",
        405: "method_not_allowed",
        409: "conflict",
        422: "business_rule_violation",
        429: "rate_limit_exceeded",
    }
    return mapping.get(http_status, "server_error")


def safe_exception_handler(exc: Exception, context: dict[str, object]) -> Response:
    """Formats every DRF exception into the standard error envelope."""
    response = exception_handler(exc, context)
    rid = request_id_var.get() or None

    if response is not None:
        raw_data = response.data
        message = "Request could not be processed."
        details: object = {}

        if isinstance(raw_data, dict):
            if "detail" in raw_data and len(raw_data) == 1:
                message = str(raw_data["detail"])
            else:
                message = "Validation failed for one or more fields."
                details = raw_data
        elif isinstance(raw_data, list):
            message = str(raw_data[0]) if raw_data else message
            details = raw_data

        response.data = {
            "error": {
                "code": _error_code_for_status(response.status_code),
                "message": message,
                "details": details,
                "request_id": rid,
            }
        }
        return response

    # Unexpected internal error: log safely without leaking details to client.
    logger.exception("unhandled_api_exception", extra={"request_id": rid})
    return Response(
        {
            "error": {
                "code": "internal_server_error",
                "message": "An unexpected error occurred. Please try again later.",
                "details": {},
                "request_id": rid,
            }
        },
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )
