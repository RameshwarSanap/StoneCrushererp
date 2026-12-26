from django.db import transaction
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ModelViewSet

from apps.accounts.models import Role, RoleCode, UserPlantRole
from apps.accounts.permissions import IsActiveOrgUser, require_permission
from apps.accounts.selectors import get_allowed_plant_ids
from apps.audit.services import log_audit_event

from .models import OrganizationSettings, Plant
from .serializers import OrganizationSettingsSerializer, PlantSerializer


class OrganizationSettingsView(APIView):
    permission_classes = [require_permission("org.settings.manage")]

    def _get_settings(self, request: Request) -> OrganizationSettings:
        obj, _ = OrganizationSettings.objects.select_related("organization").get_or_create(
            organization_id=request.user.organization_id  # type: ignore[union-attr]
        )
        return obj

    def get(self, request: Request) -> Response:
        return Response(OrganizationSettingsSerializer(self._get_settings(request)).data)

    def patch(self, request: Request) -> Response:
        settings_obj = self._get_settings(request)
        previous = OrganizationSettingsSerializer(settings_obj).data
        serializer = OrganizationSettingsSerializer(settings_obj, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save(updated_by=request.user)
        log_audit_event(
            action="organization.settings_updated",
            entity_type="organization_settings",
            entity_id=str(settings_obj.pk),
            actor=request.user,
            organization=settings_obj.organization,
            previous_values=previous,
            new_values=serializer.data,
            request=request,
        )
        return Response(serializer.data)


class PlantViewSet(ModelViewSet):
    serializer_class = PlantSerializer
    search_fields = ["code", "name", "city"]
    ordering_fields = ["code", "name", "created_at"]
    filterset_fields = ["is_active", "state"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_permissions(self):
        if self.action in ("create", "partial_update", "deactivate"):
            return [require_permission("plants.manage")()]
        return [IsActiveOrgUser(), require_permission("plants.view")()]

    def get_queryset(self):
        user = self.request.user
        allowed = get_allowed_plant_ids(user)  # type: ignore[arg-type]
        if not allowed:
            return Plant.objects.none()
        return Plant.objects.filter(
            organization_id=user.organization_id,  # type: ignore[union-attr]
            id__in=allowed,
        )

    def get_object(self):
        try:
            return super().get_object()
        except Exception as exc:
            raise NotFound("Plant not found.") from exc

    def perform_create(self, serializer: PlantSerializer) -> None:
        user = self.request.user
        with transaction.atomic():
            plant = serializer.save(
                organization_id=user.organization_id,  # type: ignore[union-attr]
                created_by=user,
                updated_by=user,
            )
            owner_role = Role.objects.filter(code=RoleCode.OWNER).first()
            if owner_role:
                UserPlantRole.objects.get_or_create(
                    user=user,
                    plant=plant,
                    role=owner_role,
                    defaults={"is_active": True, "created_by": user, "updated_by": user},
                )
            log_audit_event(
                action="plant.created",
                entity_type="plant",
                entity_id=str(plant.pk),
                actor=user,
                organization=plant.organization,
                plant=plant,
                new_values={"code": plant.code, "name": plant.name},
                request=self.request,
            )

    def perform_update(self, serializer: PlantSerializer) -> None:
        instance = serializer.instance
        previous = {"name": instance.name, "city": instance.city, "state": instance.state}
        plant = serializer.save(updated_by=self.request.user)
        log_audit_event(
            action="plant.updated",
            entity_type="plant",
            entity_id=str(plant.pk),
            actor=self.request.user,
            organization=plant.organization,
            plant=plant,
            previous_values=previous,
            new_values={"name": plant.name, "city": plant.city, "state": plant.state},
            request=self.request,
        )

    @action(detail=True, methods=["post"])
    def deactivate(self, request: Request, pk: str | None = None) -> Response:
        plant = self.get_object()
        if not plant.is_active:
            return Response(PlantSerializer(plant).data)
        plant.is_active = False
        plant.updated_by = request.user
        plant.save(update_fields=["is_active", "updated_by", "updated_at"])
        log_audit_event(
            action="plant.deactivated",
            entity_type="plant",
            entity_id=str(plant.pk),
            actor=request.user,
            organization=plant.organization,
            plant=plant,
            request=request,
        )
        return Response(PlantSerializer(plant).data, status=status.HTTP_200_OK)
