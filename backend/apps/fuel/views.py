from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from apps.accounts.permissions import require_permission
from apps.accounts.selectors import get_allowed_plant_ids, scope_queryset_to_user
from apps.finance.services import IdempotencyConflictError, run_idempotent
from apps.fleet.models import Driver, Vehicle

from .models import FuelTank, FuelTransaction, FuelTxnType
from .services import calculate_vehicle_efficiency, record_fuel_transaction


class FuelTankSerializer(serializers.ModelSerializer):
    plant_code = serializers.CharField(source="plant.code", read_only=True)
    is_low_stock = serializers.SerializerMethodField()

    class Meta:
        model = FuelTank
        fields = [
            "id",
            "plant",
            "plant_code",
            "code",
            "name",
            "capacity_l",
            "current_level_l",
            "average_cost_per_l",
            "low_stock_threshold_l",
            "is_low_stock",
            "is_active",
        ]
        read_only_fields = [
            "id",
            "plant_code",
            "current_level_l",
            "average_cost_per_l",
            "is_low_stock",
            "is_active",
        ]

    def get_is_low_stock(self, obj: FuelTank) -> bool:
        return obj.current_level_l <= obj.low_stock_threshold_l


class FuelTxnSerializer(serializers.ModelSerializer):
    vehicle_reg = serializers.CharField(
        source="vehicle.registration_no", read_only=True, default=None
    )
    tank_code = serializers.CharField(source="tank.code", read_only=True, default=None)

    class Meta:
        model = FuelTransaction
        fields = [
            "id",
            "txn_no",
            "txn_date",
            "txn_type",
            "tank",
            "tank_code",
            "vehicle",
            "vehicle_reg",
            "quantity_litres",
            "price_per_litre",
            "total_cost",
            "odometer_reading",
            "engine_hours",
            "supplier_name",
            "invoice_ref",
            "status",
            "anomaly_flagged",
            "anomaly_reason",
            "created_at",
        ]
        read_only_fields = fields


class RecordFuelInputSerializer(serializers.Serializer):
    txn_date = serializers.DateField()
    txn_type = serializers.ChoiceField(choices=FuelTxnType.choices)
    tank = serializers.UUIDField(required=False, allow_null=True)
    vehicle = serializers.UUIDField(required=False, allow_null=True)
    driver = serializers.UUIDField(required=False, allow_null=True)
    quantity_litres = serializers.DecimalField(
        max_digits=14, decimal_places=3, min_value=Decimal("0.001")
    )
    price_per_litre = serializers.DecimalField(
        max_digits=14, decimal_places=4, min_value=Decimal("0.0000"), default=Decimal("0.0000")
    )
    odometer_reading = serializers.DecimalField(
        max_digits=14, decimal_places=3, required=False, allow_null=True
    )
    engine_hours = serializers.DecimalField(
        max_digits=14, decimal_places=3, required=False, allow_null=True
    )
    supplier_name = serializers.CharField(
        max_length=120, required=False, allow_blank=True, default=""
    )
    invoice_ref = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")


class FuelTankViewSet(ModelViewSet):
    serializer_class = FuelTankSerializer
    filterset_fields = ["plant", "is_active"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_permissions(self):
        if self.action in ("create", "partial_update"):
            return [require_permission("fuel.approve")()]
        return [require_permission("fuel.view")()]

    def get_queryset(self):
        return scope_queryset_to_user(
            FuelTank.objects.select_related("plant"), self.request.user  # type: ignore[arg-type]
        )

    def perform_create(self, serializer: FuelTankSerializer) -> None:
        plant = serializer.validated_data["plant"]
        if plant.pk not in get_allowed_plant_ids(self.request.user):  # type: ignore[arg-type]
            raise ValidationError({"plant": "Plant not authorized."})
        serializer.save(
            organization_id=self.request.user.organization_id,  # type: ignore[union-attr]
            created_by=self.request.user,
            updated_by=self.request.user,
        )


class FuelTransactionViewSet(ModelViewSet):
    serializer_class = FuelTxnSerializer
    filterset_fields = ["plant", "txn_type", "vehicle", "tank", "anomaly_flagged"]
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        if self.action == "create":
            return [require_permission("fuel.record")()]
        return [require_permission("fuel.view")()]

    def get_queryset(self):
        return scope_queryset_to_user(
            FuelTransaction.objects.select_related("vehicle", "tank"),
            self.request.user,  # type: ignore[arg-type]
        )

    def create(self, request: Request, *args: object, **kwargs: object) -> Response:
        idemp_key = request.headers.get("Idempotency-Key", "").strip()
        if not idemp_key:
            raise ValidationError("Idempotency-Key header is required.")
        ser = RecordFuelInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        allowed = get_allowed_plant_ids(request.user)  # type: ignore[arg-type]

        tank = None
        if d.get("tank"):
            tank = FuelTank.objects.filter(
                pk=d["tank"], organization_id=request.user.organization_id, plant_id__in=allowed  # type: ignore[union-attr]
            ).first()
            if tank is None:
                raise NotFound("Fuel tank not found.")
        vehicle = None
        if d.get("vehicle"):
            vehicle = Vehicle.objects.filter(
                pk=d["vehicle"], organization_id=request.user.organization_id, plant_id__in=allowed  # type: ignore[union-attr]
            ).first()
            if vehicle is None:
                raise NotFound("Vehicle not found.")
        driver = None
        if d.get("driver"):
            driver = Driver.objects.filter(
                pk=d["driver"], organization_id=request.user.organization_id, plant_id__in=allowed  # type: ignore[union-attr]
            ).first()
            if driver is None:
                raise NotFound("Driver not found.")

        def _op() -> tuple[int, dict[str, object]]:
            txn = record_fuel_transaction(
                txn_date=d["txn_date"],
                txn_type=d["txn_type"],
                quantity_litres=d["quantity_litres"],
                price_per_litre=d["price_per_litre"],
                idempotency_key=idemp_key,
                actor=request.user,
                tank=tank,
                vehicle=vehicle,
                driver=driver,
                odometer_reading=d.get("odometer_reading"),
                engine_hours=d.get("engine_hours"),
                supplier_name=d.get("supplier_name", ""),
                invoice_ref=d.get("invoice_ref", ""),
                request=request,
            )
            return status.HTTP_201_CREATED, dict(FuelTxnSerializer(txn).data)

        try:
            code, body, replayed = run_idempotent(
                organization=request.user.organization,  # type: ignore[arg-type]
                scope="fuel_transaction",
                key=idemp_key,
                payload=request.data,
                operation=_op,
            )
        except IdempotencyConflictError as exc:
            return Response(
                {"error": {"code": "idempotency_conflict", "message": str(exc), "details": {}}},
                status=status.HTTP_409_CONFLICT,
            )
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc

        resp = Response(body, status=code)
        resp["X-Idempotent-Replay"] = "true" if replayed else "false"
        return resp

    @action(detail=False, methods=["get"])
    def analytics(self, request: Request) -> Response:
        vehicle_id = request.query_params.get("vehicle")
        if not vehicle_id:
            raise ValidationError("vehicle query parameter is required.")
        allowed = get_allowed_plant_ids(request.user)  # type: ignore[arg-type]
        vehicle = Vehicle.objects.filter(
            pk=vehicle_id, organization_id=request.user.organization_id, plant_id__in=allowed  # type: ignore[union-attr]
        ).first()
        if vehicle is None:
            raise NotFound("Vehicle not found.")
        return Response(calculate_vehicle_efficiency(vehicle))
