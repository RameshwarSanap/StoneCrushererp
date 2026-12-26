import uuid
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from apps.accounts.permissions import require_permission
from apps.accounts.selectors import get_allowed_plant_ids, scope_queryset_to_user
from common.constants import round_money

from .models import MaintenanceRecord
from .services import approve_maintenance_record


class MaintenanceSerializer(serializers.ModelSerializer):
    vehicle_reg = serializers.CharField(
        source="vehicle.registration_no", read_only=True, default=None
    )

    class Meta:
        model = MaintenanceRecord
        fields = [
            "id",
            "record_no",
            "plant",
            "vehicle",
            "vehicle_reg",
            "asset_name",
            "maintenance_type",
            "reported_date",
            "service_date",
            "issue_description",
            "technician",
            "labour_cost",
            "spare_part_cost",
            "total_cost",
            "downtime_hours",
            "next_service_date",
            "status",
            "approved_at",
        ]
        read_only_fields = ["id", "record_no", "vehicle_reg", "total_cost", "status", "approved_at"]

    def validate(self, attrs: dict[str, object]) -> dict[str, object]:
        labour = round_money(Decimal(str(attrs.get("labour_cost", "0.00"))))
        spare = round_money(Decimal(str(attrs.get("spare_part_cost", "0.00"))))
        attrs["total_cost"] = round_money(labour + spare)
        return attrs


class MaintenanceViewSet(ModelViewSet):
    serializer_class = MaintenanceSerializer
    filterset_fields = ["plant", "vehicle", "maintenance_type", "status"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_permissions(self):
        if self.action == "approve":
            return [require_permission("maintenance.approve")()]
        if self.action in ("create", "partial_update"):
            return [require_permission("maintenance.record")()]
        return [require_permission("maintenance.view")()]

    def get_queryset(self):
        return scope_queryset_to_user(
            MaintenanceRecord.objects.select_related("vehicle"),
            self.request.user,  # type: ignore[arg-type]
        )

    def perform_create(self, serializer: MaintenanceSerializer) -> None:
        plant = serializer.validated_data["plant"]
        if plant.pk not in get_allowed_plant_ids(self.request.user):  # type: ignore[arg-type]
            raise ValidationError({"plant": "Plant not authorized."})
        serializer.save(
            organization_id=self.request.user.organization_id,  # type: ignore[union-attr]
            record_no=f"MNT-{uuid.uuid4().hex[:8].upper()}",
            created_by=self.request.user,
            updated_by=self.request.user,
        )

    @action(detail=True, methods=["post"])
    def approve(self, request: Request, pk: str | None = None) -> Response:
        record = self.get_object()
        try:
            updated = approve_maintenance_record(
                record=record, actor=request.user, request=request
            )
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        return Response(MaintenanceSerializer(updated).data)
