"""Strictly scoped authorization selectors preventing cross-org and cross-plant access."""
from uuid import UUID

from django.db.models import QuerySet

from .models import RoleCode, User, UserPlantRole


def get_active_plant_roles(user: User) -> QuerySet[UserPlantRole]:
    if not user or not user.is_authenticated or not user.is_active or not user.organization_id:
        return UserPlantRole.objects.none()
    return UserPlantRole.objects.select_related("plant", "role").filter(
        user=user,
        is_active=True,
        plant__is_active=True,
        plant__organization_id=user.organization_id,
    )


def get_allowed_plant_ids(user: User) -> set[UUID]:
    """Return every active Plant UUID this user is authorized to access within their org."""
    if not user or not user.is_authenticated or not user.is_active or not user.organization_id:
        return set()
    return set(get_active_plant_roles(user).values_list("plant_id", flat=True))


def is_org_owner(user: User) -> bool:
    if not user or not user.is_authenticated or not user.is_active or not user.organization_id:
        return False
    return get_active_plant_roles(user).filter(role__code=RoleCode.OWNER).exists()


def get_effective_permissions(user: User, plant_id: UUID | None = None) -> set[str]:
    """Return all granular permission codes granted to the user (optionally for one plant)."""
    if not user or not user.is_authenticated or not user.is_active or not user.organization_id:
        return set()
    qs = get_active_plant_roles(user)
    if plant_id is not None:
        qs = qs.filter(plant_id=plant_id)
    role_ids = list(qs.values_list("role_id", flat=True).distinct())
    if not role_ids:
        return set()
    from .models import RolePermission

    return set(
        RolePermission.objects.filter(role_id__in=role_ids).values_list(
            "permission__code", flat=True
        )
    )


def user_has_permission(user: User, perm_code: str, plant_id: UUID | None = None) -> bool:
    """Deny-by-default check for a single permission code."""
    return perm_code in get_effective_permissions(user, plant_id=plant_id)


def scope_queryset_to_user(
    queryset: QuerySet,
    user: User,
    *,
    org_field: str = "organization_id",
    plant_field: str | None = "plant_id",
) -> QuerySet:
    """Scope any queryset strictly to the user's organization and authorized plants."""
    if not user or not user.is_authenticated or not user.is_active or not user.organization_id:
        return queryset.none()
    scoped = queryset.filter(**{org_field: user.organization_id})
    if plant_field is not None:
        allowed_plants = get_allowed_plant_ids(user)
        if not allowed_plants:
            return queryset.none()
        scoped = scoped.filter(**{f"{plant_field}__in": allowed_plants})
    return scoped
