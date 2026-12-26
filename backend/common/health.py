"""Liveness and readiness probes for container orchestration and monitoring."""
from django.core.cache import cache
from django.db import connections
from django.db.utils import OperationalError
from django.http import HttpRequest, JsonResponse


def liveness_view(request: HttpRequest) -> JsonResponse:
    """Lightweight process health check (never touches external services)."""
    return JsonResponse({"status": "ok", "service": "stonecrusher-erp"})


def readiness_view(request: HttpRequest) -> JsonResponse:
    """Verifies database and cache reachability without exposing credentials or internals."""
    checks: dict[str, str] = {}
    healthy = True

    try:
        with connections["default"].cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        checks["database"] = "ok"
    except OperationalError:
        checks["database"] = "unavailable"
        healthy = False
    except Exception:  # noqa: BLE001
        checks["database"] = "error"
        healthy = False

    try:
        cache.set("__health_probe__", "1", timeout=5)
        checks["cache"] = "ok" if cache.get("__health_probe__") == "1" else "error"
        if checks["cache"] != "ok":
            healthy = False
    except Exception:  # noqa: BLE001
        checks["cache"] = "unavailable"
        healthy = False

    status_code = 200 if healthy else 503
    return JsonResponse(
        {"status": "ready" if healthy else "degraded", "checks": checks},
        status=status_code,
    )
