"""Core authentication, MFA, session security, and RBAC services."""
import time
from datetime import timedelta
from typing import Any

from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.services import log_audit_event
from apps.organizations.models import Plant

from .models import MFARecoveryCode, Role, RoleCode, User, UserPlantRole
from .permissions import REAUTH_SESSION_KEY
from .selectors import is_org_owner
from .totp import (
    build_otpauth_uri,
    generate_recovery_codes,
    generate_totp_secret,
    verify_totp_code,
)

MAX_FAILED_ATTEMPTS = 5
LOCKOUT_MINUTES = 15
MFA_PENDING_USER_KEY = "scerp_mfa_pending_user_id"
MFA_PENDING_TS_KEY = "scerp_mfa_pending_ts"
MFA_CHALLENGE_TTL_SECONDS = 300


class AuthenticationFailedError(Exception):
    """Safe generic auth failure (never leaks whether an account exists)."""


def _lock_if_needed(user: User) -> None:
    user.failed_login_attempts += 1
    if user.failed_login_attempts >= MAX_FAILED_ATTEMPTS:
        user.locked_until = timezone.now() + timedelta(minutes=LOCKOUT_MINUTES)
    user.save(update_fields=["failed_login_attempts", "locked_until", "updated_at"])


def _reset_failures(user: User) -> None:
    if user.failed_login_attempts or user.locked_until:
        user.failed_login_attempts = 0
        user.locked_until = None
        user.save(update_fields=["failed_login_attempts", "locked_until", "updated_at"])


def complete_login(request: Any, user: User) -> None:
    """Log user in and explicitly rotate session identifier to prevent session fixation."""
    login(request, user)
    request.session.cycle_key()
    request.session[REAUTH_SESSION_KEY] = int(time.time())
    request.session.pop(MFA_PENDING_USER_KEY, None)
    request.session.pop(MFA_PENDING_TS_KEY, None)
    log_audit_event(
        action="auth.login_success",
        entity_type="user",
        entity_id=str(user.pk),
        actor=user,
        organization=user.organization,
        request=request,
    )


def initiate_login(*, request: Any, email: str, password: str) -> dict[str, Any]:
    """Authenticate credentials safely with generic errors, lockout, and MFA challenge."""
    normalized = (email or "").strip().lower()
    existing = User.objects.select_related("organization").filter(email=normalized).first()

    if existing and existing.locked_until and existing.locked_until > timezone.now():
        log_audit_event(
            action="auth.login_blocked_locked",
            entity_type="user",
            entity_id=str(existing.pk),
            organization=existing.organization,
            request=request,
        )
        raise AuthenticationFailedError("Invalid credentials. Please try again.")

    user = authenticate(request=request, email=normalized, password=password)
    if user is None or not user.is_active:
        if existing is not None:
            _lock_if_needed(existing)
        log_audit_event(
            action="auth.login_failed",
            entity_type="user",
            entity_id=str(existing.pk) if existing else "",
            organization=existing.organization if existing else None,
            new_values={"email": normalized},
            request=request,
        )
        raise AuthenticationFailedError("Invalid credentials. Please try again.")

    _reset_failures(user)

    if user.mfa_enabled:
        request.session.cycle_key()
        request.session[MFA_PENDING_USER_KEY] = str(user.pk)
        request.session[MFA_PENDING_TS_KEY] = int(time.time())
        return {"mfa_required": True, "user": None}

    complete_login(request, user)
    return {"mfa_required": False, "user": user}


def verify_mfa_login_challenge(*, request: Any, code: str) -> User:
    """Finish a login that paused at the MFA challenge step."""
    user_id = request.session.get(MFA_PENDING_USER_KEY)
    ts = request.session.get(MFA_PENDING_TS_KEY)
    if not user_id or not isinstance(ts, int | float):
        raise AuthenticationFailedError("MFA challenge expired. Please sign in again.")
    if (time.time() - float(ts)) > MFA_CHALLENGE_TTL_SECONDS:
        request.session.pop(MFA_PENDING_USER_KEY, None)
        request.session.pop(MFA_PENDING_TS_KEY, None)
        raise AuthenticationFailedError("MFA challenge expired. Please sign in again.")

    user = User.objects.select_related("organization").filter(pk=user_id, is_active=True).first()
    if user is None or not user.mfa_enabled:
        raise AuthenticationFailedError("Invalid verification code.")

    if not verify_totp_or_recovery(user=user, code=code):
        _lock_if_needed(user)
        log_audit_event(
            action="auth.mfa_failed",
            entity_type="user",
            entity_id=str(user.pk),
            organization=user.organization,
            request=request,
        )
        raise AuthenticationFailedError("Invalid verification code.")

    _reset_failures(user)
    complete_login(request, user)
    return user


def verify_totp_or_recovery(*, user: User, code: str) -> bool:
    """Accept a valid TOTP token OR consume a single-use hashed recovery code."""
    if verify_totp_code(user.mfa_secret, code):
        return True
    cleaned = code.strip().upper()
    with transaction.atomic():
        for rec in MFARecoveryCode.objects.select_for_update().filter(
            user=user, used_at__isnull=True
        ):
            if check_password(cleaned, rec.code_hash):
                rec.used_at = timezone.now()
                rec.save(update_fields=["used_at"])
                return True
    return False


def perform_logout(request: Any) -> None:
    user = request.user if getattr(request.user, "is_authenticated", False) else None
    if user is not None:
        log_audit_event(
            action="auth.logout",
            entity_type="user",
            entity_id=str(user.pk),
            actor=user,
            organization=user.organization,
            request=request,
        )
    logout(request)


def reauthenticate_user(*, request: Any, user: User, password: str, mfa_code: str = "") -> None:
    """Verify current password (and MFA if enabled) to open a short sensitive-action window."""
    if not user.check_password(password):
        log_audit_event(
            action="auth.reauth_failed",
            entity_type="user",
            entity_id=str(user.pk),
            actor=user,
            organization=user.organization,
            request=request,
        )
        raise AuthenticationFailedError("Re-authentication failed.")
    if user.mfa_enabled and not verify_totp_or_recovery(user=user, code=mfa_code):
        raise AuthenticationFailedError("Re-authentication failed.")
    request.session[REAUTH_SESSION_KEY] = int(time.time())
    log_audit_event(
        action="auth.reauth_success",
        entity_type="user",
        entity_id=str(user.pk),
        actor=user,
        organization=user.organization,
        request=request,
    )


def change_user_password(
    *,
    request: Any,
    user: User,
    current_password: str,
    new_password: str,
) -> None:
    """Validate and rotate password, keeping the active session while invalidating others."""
    if not user.check_password(current_password):
        raise AuthenticationFailedError("Current password is incorrect.")
    validate_password(new_password, user=user)
    with transaction.atomic():
        user.set_password(new_password)
        user.password_changed_at = timezone.now()
        user.save(update_fields=["password", "password_changed_at", "updated_at"])
        # Updating auth hash invalidates all other sessions using the old hash.
        update_session_auth_hash(request, user)
        log_audit_event(
            action="auth.password_changed",
            entity_type="user",
            entity_id=str(user.pk),
            actor=user,
            organization=user.organization,
            request=request,
        )


def start_mfa_setup(*, user: User) -> dict[str, str]:
    secret = generate_totp_secret()
    user.mfa_pending_secret = secret
    user.save(update_fields=["mfa_pending_secret", "updated_at"])
    return {
        "secret": secret,
        "otpauth_uri": build_otpauth_uri(secret=secret, email=user.email),
    }


def confirm_mfa_setup(*, request: Any, user: User, code: str) -> list[str]:
    """Activate MFA once user proves authenticator possession; returns plaintext recovery codes."""
    if not user.mfa_pending_secret:
        raise ValidationError("No pending MFA setup found.")
    if not verify_totp_code(user.mfa_pending_secret, code):
        raise AuthenticationFailedError("Invalid authenticator code.")

    recovery_codes = generate_recovery_codes(count=8)
    with transaction.atomic():
        user.mfa_secret = user.mfa_pending_secret
        user.mfa_pending_secret = ""  # nosec B105
        user.mfa_enabled = True
        user.save(update_fields=["mfa_secret", "mfa_pending_secret", "mfa_enabled", "updated_at"])
        user.mfa_recovery_codes.all().delete()
        MFARecoveryCode.objects.bulk_create(
            [MFARecoveryCode(user=user, code_hash=make_password(rc)) for rc in recovery_codes]
        )
        log_audit_event(
            action="auth.mfa_enabled",
            entity_type="user",
            entity_id=str(user.pk),
            actor=user,
            organization=user.organization,
            request=request,
        )
    return recovery_codes


def disable_mfa(*, request: Any, user: User) -> None:
    with transaction.atomic():
        user.mfa_enabled = False
        user.mfa_secret = ""  # nosec B105
        user.mfa_pending_secret = ""  # nosec B105
        user.save(update_fields=["mfa_secret", "mfa_pending_secret", "mfa_enabled", "updated_at"])
        user.mfa_recovery_codes.all().delete()
        log_audit_event(
            action="auth.mfa_disabled",
            entity_type="user",
            entity_id=str(user.pk),
            actor=user,
            organization=user.organization,
            request=request,
        )


def assign_user_plant_role(
    *,
    request: Any,
    actor: User,
    target_user: User,
    plant: Plant,
    role_code: str,
) -> UserPlantRole:
    """Owner-only role grant strictly constrained to actor's own organization."""
    if not is_org_owner(actor):
        raise PermissionDenied("Only an Organization Owner can assign roles.")
    if target_user.organization_id != actor.organization_id:
        raise PermissionDenied("Cannot assign roles to users outside your organization.")
    if plant.organization_id != actor.organization_id:
        raise PermissionDenied("Cannot assign roles on plants outside your organization.")
    if target_user.is_superuser:
        raise PermissionDenied("Technical superusers cannot be assigned ordinary business roles.")
    if role_code not in RoleCode.values:
        raise ValidationError("Invalid role code.")

    role = Role.objects.get(code=role_code)
    with transaction.atomic():
        assignment, created = UserPlantRole.objects.update_or_create(
            user=target_user,
            plant=plant,
            role=role,
            defaults={"is_active": True, "updated_by": actor, "created_by": actor},
        )
        log_audit_event(
            action="rbac.role_assigned",
            entity_type="user_plant_role",
            entity_id=str(assignment.pk),
            actor=actor,
            organization=actor.organization,
            plant=plant,
            new_values={
                "target_user_id": str(target_user.pk),
                "target_email": target_user.email,
                "plant_code": plant.code,
                "role_code": role_code,
                "created": created,
            },
            request=request,
        )
    return assignment


def revoke_user_plant_role(
    *,
    request: Any,
    actor: User,
    assignment: UserPlantRole,
) -> UserPlantRole:
    if not is_org_owner(actor):
        raise PermissionDenied("Only an Organization Owner can revoke roles.")
    if assignment.plant.organization_id != actor.organization_id:
        raise PermissionDenied("Cannot modify roles outside your organization.")
    with transaction.atomic():
        assignment.is_active = False
        assignment.updated_by = actor
        assignment.save(update_fields=["is_active", "updated_by", "updated_at"])
        log_audit_event(
            action="rbac.role_revoked",
            entity_type="user_plant_role",
            entity_id=str(assignment.pk),
            actor=actor,
            organization=actor.organization,
            plant=assignment.plant,
            previous_values={"is_active": True, "role_code": assignment.role.code},
            new_values={"is_active": False},
            request=request,
        )
    return assignment
