import uuid

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from apps.accounts.permissions import require_permission
from apps.accounts.selectors import get_allowed_plant_ids, scope_queryset_to_user
from apps.inventory.services import InsufficientStockError

from .models import ProductionRecord, ProductionShift
from .services import approve_production_record


class ProductionShiftSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductionShift
        fields = ["id", "plant", "code", "name", "is_active"]
        read_only_fields = ["id", "is_active"]


class ProductionRecordSerializer(serializers.ModelSerializer):
    finished_material_code = serializers.CharField(
        source="finished_material.code", read_only=True
    )
    finished_material_name = serializers.CharField(
        source="finished_material.name", read_only=True
    )

    class Meta:
        model = ProductionRecord
        fields = [
            "id",
            "record_no",
            "plant",
            "production_date",
            "shift",
            "machine_name",
            "vehicle",
            "operator",
            "raw_material",
            "raw_location",
            "raw_qty_consumed",
            "finished_material",
            "finished_material_code",
            "finished_material_name",
            "finished_location",
            "finished_qty_produced",
            "rejected_qty",
            "target_qty",
            "operating_hours",
            "downtime_hours",
            "unusual_loss_flagged",
            "status",
            "notes",
            "approved_at",
        ]
        read_only_fields = [
            "id",
            "record_no",
            "finished_material_code",
            "finished_material_name",
            "unusual_loss_flagged",
            "status",
            "approved_at",
        ]


class ProductionShiftViewSet(ModelViewSet):
    serializer_class = ProductionShiftSerializer
    filterset_fields = ["plant", "is_active"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_permissions(self):
        if self.action in ("create", "partial_update"):
            return [require_permission("production.approve")()]
        return [require_permission("production.view")()]

    def get_queryset(self):
        return scope_queryset_to_user(
            ProductionShift.objects.all(), self.request.user  # type: ignore[arg-type]
        )

    def perform_create(self, serializer: ProductionShiftSerializer) -> None:
        plant = serializer.validated_data["plant"]
        if plant.pk not in get_allowed_plant_ids(self.request.user):  # type: ignore[arg-type]
            raise ValidationError({"plant": "Plant not authorized."})
        serializer.save(
            organization_id=self.request.user.organization_id,  # type: ignore[union-attr]
            created_by=self.request.user,
            updated_by=self.request.user,
        )


class ProductionRecordViewSet(ModelViewSet):
    serializer_class = ProductionRecordSerializer
    filterset_fields = ["plant", "status", "production_date", "finished_material"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_permissions(self):
        if self.action == "approve":
            return [require_permission("production.approve")()]
        if self.action in ("create", "partial_update"):
            return [require_permission("production.record")()]
        return [require_permission("production.view")()]

    def get_queryset(self):
        return scope_queryset_to_user(
            ProductionRecord.objects.select_related("finished_material", "plant"),
            self.request.user,  # type: ignore[arg-type]
        )

    def perform_create(self, serializer: ProductionRecordSerializer) -> None:
        plant = serializer.validated_data["plant"]
        if plant.pk not in get_allowed_plant_ids(self.request.user):  # type: ignore[arg-type]
            raise ValidationError({"plant": "Plant not authorized."})
        serializer.save(
            organization_id=self.request.user.organization_id,  # type: ignore[union-attr]
            record_no=f"PRD-{uuid.uuid4().hex[:8].upper()}",
            created_by=self.request.user,
            updated_by=self.request.user,
        )

    @action(detail=True, methods=["post"])
    def approve(self, request: Request, pk: str | None = None) -> Response:
        record = self.get_object()
        try:
            updated = approve_production_record(
                record=record, actor=request.user, request=request
            )
        except InsufficientStockError as exc:
            return Response(
                {"error": {"code": "insufficient_stock", "message": str(exc), "details": {}}},
                status=status.HTTP_409_CONFLICT,
            )
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        return Response(ProductionRecordSerializer(updated).data)
