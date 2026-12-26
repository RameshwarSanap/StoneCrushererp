"""Audit logging service — always scrubs sensitive fields before persistence."""
from typing import Any

from common.logging import request_id_var, scrub_value

from .models import AuditLog


def _extract_ip(request: Any | None) -> str | None:
    if request is None:
        return None
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return str(forwarded.split(",")[0]).strip()
    remote = request.META.get("REMOTE_ADDR")
    return str(remote) if remote else None


def log_audit_event(
    *,
    action: str,
    entity_type: str,
    entity_id: str = "",
    actor: Any | None = None,
    organization: Any | None = None,
    plant: Any | None = None,
    previous_values: dict[str, Any] | None = None,
    new_values: dict[str, Any] | None = None,
    reason: str = "",
    request: Any | None = None,
) -> AuditLog:
    """Append a scrubbed AuditLog record."""
    resolved_org = organization or (
        getattr(actor, "organization", None) if actor and getattr(actor, "pk", None) else None
    )
    resolved_actor = actor if actor and getattr(actor, "is_authenticated", False) else None
    rid = getattr(request, "request_id", None) or request_id_var.get() or ""

    return AuditLog.objects.create(
        organization=resolved_org,
        plant=plant,
        actor=resolved_actor,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        request_id=str(rid),
        ip_address=_extract_ip(request),
        previous_values=scrub_value(previous_values or {}),
        new_values=scrub_value(new_values or {}),
        reason=reason,
    )
