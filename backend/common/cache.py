"""Tenant-scoped cache key construction.

Prevents cross-organization and cross-plant cache leakage.
"""
import hashlib


def build_scoped_cache_key(
    *,
    organization_id: str,
    namespace: str,
    key: str,
    plant_id: str | None = None,
    role_scope: str | None = None,
) -> str:
    """Build a deterministic cache key always scoped to organization (and plant/role)."""
    if not organization_id:
        raise ValueError("organization_id is required for scoped cache keys.")
    if not namespace or not key:
        raise ValueError("namespace and key must be non-empty.")

    plant_segment = plant_id or "all"
    scope_digest = (
        hashlib.sha256(role_scope.encode("utf-8")).hexdigest()[:12] if role_scope else "shared"
    )
    safe_key = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
    return (
        f"org:{organization_id}:plant:{plant_segment}"
        f":scope:{scope_digest}:{namespace}:{safe_key}"
    )
