"""Deny-by-default DRF permission classes enforcing RBAC, org/plant scope, and re-auth."""
import time
from typing import Any

from rest_framework.permissions import BasePermission
from rest_framework.request import Request

from .selectors import is_org_owner, user_has_permission

REAUTH_SESSION_KEY = "scerp_reauth_at"


class IsActiveOrgUser(BasePermission):
    """Requires an authenticated, active user belonging to an active organization."""

    message = "Active organization membership is required."

    def has_permission(self, request: Request, view: Any) -> bool:
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and getattr(user, "organization_id", None)
        )


class IsOrgOwner(IsActiveOrgUser):
    message = "Owner role is required for this action."

    def has_permission(self, request: Request, view: Any) -> bool:
        return super().has_permission(request, view) and is_org_owner(request.user)  # type: ignore[arg-type]


def require_permission(perm_code: str) -> type[BasePermission]:
    """Factory returning a deny-by-default DRF permission checking `perm_code`."""

    class _PermClass(IsActiveOrgUser):
        message = f"Permission '{perm_code}' is required."

        def has_permission(self, request: Request, view: Any) -> bool:
            if not super().has_permission(request, view):
                return False
            return user_has_permission(request.user, perm_code)  # type: ignore[arg-type]

    _PermClass.__name__ = f"HasPerm_{perm_code.replace('.', '_')}"
    return _PermClass


def has_recent_reauth(request: Request) -> bool:
    """Return True if the user recently re-authenticated within the org policy window."""
    reauth_at = request.session.get(REAUTH_SESSION_KEY)
    if not isinstance(reauth_at, int | float):
        return False
    org = getattr(request.user, "organization", None)
    window = 600
    if org is not None:
        settings_obj = getattr(org, "settings", None)
        if settings_obj is not None:
            window = int(settings_obj.reauth_window_seconds)
    return (time.time() - float(reauth_at)) <= window


class RequiresRecentReauth(IsActiveOrgUser):
    """Enforces recent password/MFA re-authentication for sensitive operations."""

    message = "Recent re-authentication is required for this sensitive action."

    def has_permission(self, request: Request, view: Any) -> bool:
        return super().has_permission(request, view) and has_recent_reauth(request)
