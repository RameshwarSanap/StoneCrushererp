from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet, ReadOnlyModelViewSet

from apps.accounts.permissions import require_permission
from apps.accounts.selectors import get_allowed_plant_ids, scope_queryset_to_user

from .models import (
    Material,
    StockAdjustmentRequest,
    StockBalance,
    StockMovement,
    StorageLocation,
)
from .services import InsufficientStockError, review_stock_adjustment, seed_default_materials


class MaterialSerializer(serializers.ModelSerializer):
    class Meta:
        model = Material
        fields = ["id", "code", "name", "category", "base_unit", "low_stock_threshold", "is_active"]
        read_only_fields = ["id", "is_active"]


class StorageLocationSerializer(serializers.ModelSerializer):
    plant_code = serializers.CharField(source="plant.code", read_only=True)

    class Meta:
        model = StorageLocation
        fields = ["id", "plant", "plant_code", "code", "name", "is_active"]
        read_only_fields = ["id", "plant_code", "is_active"]


class StockBalanceSerializer(serializers.ModelSerializer):
    material_code = serializers.CharField(source="material.code", read_only=True)
    material_name = serializers.CharField(source="material.name", read_only=True)
    base_unit = serializers.CharField(source="material.base_unit", read_only=True)
    location_name = serializers.CharField(source="storage_location.name", read_only=True)
    is_low_stock = serializers.SerializerMethodField()

    class Meta:
        model = StockBalance
        fields = [
            "id",
            "plant",
            "storage_location",
            "location_name",
            "material",
            "material_code",
            "material_name",
            "base_unit",
            "quantity_on_hand",
            "is_low_stock",
        ]
        read_only_fields = fields

    def get_is_low_stock(self, obj: StockBalance) -> bool:
        return obj.quantity_on_hand <= obj.material.low_stock_threshold


class StockMovementSerializer(serializers.ModelSerializer):
    material_code = serializers.CharField(source="material.code", read_only=True)
    location_code = serializers.CharField(source="storage_location.code", read_only=True)

    class Meta:
        model = StockMovement
        fields = [
            "id",
            "storage_location",
            "location_code",
            "material",
            "material_code",
            "movement_type",
            "quantity_delta",
            "balance_after",
            "source_type",
            "source_id",
            "reason",
            "created_at",
        ]
        read_only_fields = fields


class StockAdjustmentSerializer(serializers.ModelSerializer):
    material_code = serializers.CharField(source="material.code", read_only=True)

    class Meta:
        model = StockAdjustmentRequest
        fields = [
            "id",
            "storage_location",
            "material",
            "material_code",
            "quantity_delta",
            "reason",
            "status",
            "reviewed_at",
            "created_at",
        ]
        read_only_fields = ["id", "material_code", "status", "reviewed_at", "created_at"]


class MaterialViewSet(ModelViewSet):
    serializer_class = MaterialSerializer
    search_fields = ["code", "name"]
    filterset_fields = ["category", "is_active"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_permissions(self):
        if self.action in ("create", "partial_update", "seed_defaults"):
            return [require_permission("inventory.approve")()]
        return [require_permission("inventory.view")()]

    def get_queryset(self):
        return Material.objects.filter(organization_id=self.request.user.organization_id)  # type: ignore[union-attr]

    def perform_create(self, serializer: MaterialSerializer) -> None:
        serializer.save(
            organization_id=self.request.user.organization_id,  # type: ignore[union-attr]
            created_by=self.request.user,
            updated_by=self.request.user,
        )

    @action(detail=False, methods=["post"], url_path="seed-defaults")
    def seed_defaults(self, request: Request) -> Response:
        mats = seed_default_materials(request.user.organization)  # type: ignore[union-attr]
        return Response({"count": len(mats)})


class StorageLocationViewSet(ModelViewSet):
    serializer_class = StorageLocationSerializer
    filterset_fields = ["plant", "is_active"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_permissions(self):
        if self.action in ("create", "partial_update"):
            return [require_permission("inventory.approve")()]
        return [require_permission("inventory.view")()]

    def get_queryset(self):
        return scope_queryset_to_user(
            StorageLocation.objects.select_related("plant"),
            self.request.user,  # type: ignore[arg-type]
        )

    def perform_create(self, serializer: StorageLocationSerializer) -> None:
        plant = serializer.validated_data["plant"]
        if plant.pk not in get_allowed_plant_ids(self.request.user):  # type: ignore[arg-type]
            raise ValidationError({"plant": "Plant not authorized."})
        serializer.save(
            organization_id=self.request.user.organization_id,  # type: ignore[union-attr]
            created_by=self.request.user,
            updated_by=self.request.user,
        )


class StockBalanceViewSet(ReadOnlyModelViewSet):
    permission_classes = [require_permission("inventory.view")]
    serializer_class = StockBalanceSerializer
    filterset_fields = ["plant", "storage_location", "material"]

    def get_queryset(self):
        return scope_queryset_to_user(
            StockBalance.objects.select_related("material", "storage_location"),
            self.request.user,  # type: ignore[arg-type]
        )


class StockMovementViewSet(ReadOnlyModelViewSet):
    permission_classes = [require_permission("inventory.view")]
    serializer_class = StockMovementSerializer
    filterset_fields = ["plant", "storage_location", "material", "movement_type"]

    def get_queryset(self):
        return scope_queryset_to_user(
            StockMovement.objects.select_related("material", "storage_location"),
            self.request.user,  # type: ignore[arg-type]
        )


class StockAdjustmentViewSet(ModelViewSet):
    serializer_class = StockAdjustmentSerializer
    filterset_fields = ["plant", "status"]
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        if self.action in ("approve", "reject"):
            return [require_permission("inventory.approve")()]
        if self.action == "create":
            return [require_permission("inventory.adjust")()]
        return [require_permission("inventory.view")()]

    def get_queryset(self):
        return scope_queryset_to_user(
            StockAdjustmentRequest.objects.select_related("material", "storage_location"),
            self.request.user,  # type: ignore[arg-type]
        )

    def perform_create(self, serializer: StockAdjustmentSerializer) -> None:
        loc = serializer.validated_data["storage_location"]
        if loc.plant_id not in get_allowed_plant_ids(self.request.user):  # type: ignore[arg-type]
            raise ValidationError({"storage_location": "Location not authorized."})
        serializer.save(
            organization=loc.organization,
            plant=loc.plant,
            requested_by=self.request.user,
            created_by=self.request.user,
            updated_by=self.request.user,
        )

    def _decide(self, request: Request, approve: bool) -> Response:
        adj = self.get_object()
        try:
            updated = review_stock_adjustment(adjustment=adj, approve=approve, actor=request.user)
        except DjangoPermissionDenied as exc:
            raise PermissionDenied(str(exc)) from exc
        except InsufficientStockError as exc:
            return Response(
                {"error": {"code": "insufficient_stock", "message": str(exc), "details": {}}},
                status=status.HTTP_409_CONFLICT,
            )
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        return Response(StockAdjustmentSerializer(updated).data)

    @action(detail=True, methods=["post"])
    def approve(self, request: Request, pk: str | None = None) -> Response:
        return self._decide(request, approve=True)

    @action(detail=True, methods=["post"])
    def reject(self, request: Request, pk: str | None = None) -> Response:
        return self._decide(request, approve=False)
