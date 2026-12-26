from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from apps.organizations.models import Plant

from .models import Role, RoleCode, User, UserPlantRole
from .selectors import get_active_plant_roles, get_effective_permissions


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)


class MFAVerifySerializer(serializers.Serializer):
    code = serializers.CharField(min_length=6, max_length=16, write_only=True)


class ReauthSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    mfa_code = serializers.CharField(required=False, allow_blank=True, default="", write_only=True)


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False, min_length=12)

    def validate_new_password(self, value: str) -> str:
        validate_password(value)
        return value


class RoleSerializer(serializers.ModelSerializer):
    permissions = serializers.SlugRelatedField(many=True, read_only=True, slug_field="code")

    class Meta:
        model = Role
        fields = ["id", "code", "name", "description", "permissions"]
        read_only_fields = fields


class UserPlantRoleSerializer(serializers.ModelSerializer):
    plant_id = serializers.UUIDField(source="plant.id", read_only=True)
    plant_code = serializers.CharField(source="plant.code", read_only=True)
    plant_name = serializers.CharField(source="plant.name", read_only=True)
    role_code = serializers.CharField(source="role.code", read_only=True)
    role_name = serializers.CharField(source="role.name", read_only=True)

    class Meta:
        model = UserPlantRole
        fields = [
            "id",
            "plant_id",
            "plant_code",
            "plant_name",
            "role_code",
            "role_name",
            "is_active",
        ]
        read_only_fields = fields


class CurrentUserSerializer(serializers.ModelSerializer):
    organization = serializers.SerializerMethodField()
    plants = serializers.SerializerMethodField()
    assignments = serializers.SerializerMethodField()
    permissions = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "full_name",
            "mfa_enabled",
            "organization",
            "plants",
            "assignments",
            "permissions",
        ]
        read_only_fields = fields

    def get_organization(self, obj: User) -> dict[str, str] | None:
        if not obj.organization:
            return None
        return {
            "id": str(obj.organization.pk),
            "name": obj.organization.name,
            "slug": obj.organization.slug,
            "currency_code": obj.organization.currency_code,
            "timezone": obj.organization.timezone,
        }

    def get_plants(self, obj: User) -> list[dict[str, str]]:
        seen: dict[str, dict[str, str]] = {}
        for upr in get_active_plant_roles(obj):
            pid = str(upr.plant_id)
            if pid not in seen:
                seen[pid] = {
                    "id": pid,
                    "code": upr.plant.code,
                    "name": upr.plant.name,
                    "city": upr.plant.city,
                }
        return list(seen.values())

    def get_assignments(self, obj: User) -> list[dict[str, object]]:
        return UserPlantRoleSerializer(get_active_plant_roles(obj), many=True).data  # type: ignore[return-value]

    def get_permissions(self, obj: User) -> list[str]:
        return sorted(get_effective_permissions(obj))


class ManagedUserSerializer(serializers.ModelSerializer):
    """Serializer for Owner user listing & updates (strict allow-list, no privilege escalation)."""

    assignments = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "full_name",
            "is_active",
            "mfa_enabled",
            "assignments",
            "created_at",
        ]
        read_only_fields = ["id", "email", "is_active", "mfa_enabled", "assignments", "created_at"]

    def get_assignments(self, obj: User) -> list[dict[str, object]]:
        qs = obj.plant_roles.select_related("plant", "role").filter(is_active=True)
        return UserPlantRoleSerializer(qs, many=True).data  # type: ignore[return-value]


class CreateUserSerializer(serializers.Serializer):
    """Explicit serializer preventing mass assignment of is_superuser/is_staff/organization."""

    email = serializers.EmailField()
    full_name = serializers.CharField(max_length=160)
    password = serializers.CharField(write_only=True, trim_whitespace=False, min_length=12)
    plant_id = serializers.UUIDField(required=False)
    role_code = serializers.ChoiceField(choices=RoleCode.choices, required=False)

    def validate_email(self, value: str) -> str:
        normalized = value.strip().lower()
        if User.objects.filter(email=normalized).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return normalized

    def validate_password(self, value: str) -> str:
        validate_password(value)
        return value

    def validate(self, attrs: dict[str, object]) -> dict[str, object]:
        plant_id = attrs.get("plant_id")
        role_code = attrs.get("role_code")
        if bool(plant_id) != bool(role_code):
            raise serializers.ValidationError(
                "Both plant_id and role_code must be provided together."
            )
        if plant_id:
            actor = self.context["request"].user
            if not Plant.objects.filter(
                pk=plant_id, organization_id=actor.organization_id, is_active=True
            ).exists():
                raise serializers.ValidationError({"plant_id": "Invalid plant for organization."})
        return attrs


class AssignRoleSerializer(serializers.Serializer):
    plant_id = serializers.UUIDField()
    role_code = serializers.ChoiceField(choices=RoleCode.choices)
