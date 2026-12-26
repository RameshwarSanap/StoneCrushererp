import uuid
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from apps.accounts.permissions import require_permission
from apps.accounts.selectors import (
    get_allowed_plant_ids,
    scope_queryset_to_user,
    user_has_permission,
)
from apps.employees.models import EmploymentStatus

from .models import Driver, DriverAssignment, Vehicle, VehicleTrip
from .services import assign_driver_to_vehicle, validate_driver_eligibility


class VehicleSerializer(serializers.ModelSerializer):
    plant_code = serializers.CharField(source="plant.code", read_only=True)
    current_driver = serializers.SerializerMethodField()

    class Meta:
        model = Vehicle
        fields = [
            "id",
            "plant",
            "plant_code",
            "registration_no",
            "vehicle_type",
            "manufacturer",
            "model_name",
            "fuel_type",
            "tank_capacity_l",
            "odometer_km",
            "engine_hours",
            "status",
            "insurance_expiry",
            "permit_expiry",
            "next_service_date",
            "current_driver",
            "is_active",
        ]
        read_only_fields = ["id", "plant_code", "current_driver", "is_active"]

    def get_current_driver(self, obj: Vehicle) -> dict[str, str | None] | None:
        assignment = (
            obj.driver_assignments.select_related("driver", "driver__employee")
            .filter(is_active=True)
            .first()
        )
        if assignment is None:
            return None
        drv = assignment.driver
        return {
            "id": str(drv.pk),
            "employee_id": str(drv.employee_id) if drv.employee_id else None,
            "driver_code": drv.employee.employee_code if drv.employee else drv.driver_code,
            "full_name": drv.employee.full_name if drv.employee else drv.full_name,
        }

    def validate_registration_no(self, value: str) -> str:
        return value.strip().upper()


class DriverSerializer(serializers.ModelSerializer):
    """Single-source-of-truth driver serializer pulling live identity from Employee."""

    plant_code = serializers.CharField(source="plant.code", read_only=True)
    employee_id = serializers.UUIDField(source="employee.id", read_only=True, default=None)
    employee_code = serializers.SerializerMethodField()
    full_name = serializers.SerializerMethodField()
    mobile_number = serializers.SerializerMethodField()
    driver_profile_id = serializers.SerializerMethodField()
    licence_category = serializers.SerializerMethodField()
    driving_experience = serializers.SerializerMethodField()
    verification_status = serializers.SerializerMethodField()
    assigned_vehicle = serializers.SerializerMethodField()
    current_rate = serializers.SerializerMethodField()
    employee_status = serializers.SerializerMethodField()

    class Meta:
        model = Driver
        fields = [
            "id",
            "plant",
            "plant_code",
            "employee_id",
            "employee_code",
            "driver_code",
            "full_name",
            "mobile_number",
            "driver_profile_id",
            "licence_number",
            "licence_category",
            "licence_expiry",
            "driving_experience",
            "verification_status",
            "assigned_vehicle",
            "current_rate",
            "employee_status",
            "status",
            "is_active",
        ]
        read_only_fields = fields

    def get_employee_code(self, obj: Driver) -> str:
        return obj.employee.employee_code if obj.employee else obj.driver_code

    def get_full_name(self, obj: Driver) -> str:
        return obj.employee.full_name if obj.employee else obj.full_name

    def get_mobile_number(self, obj: Driver) -> str:
        return obj.employee.mobile_number if obj.employee else obj.mobile_number

    def get_employee_status(self, obj: Driver) -> str:
        return obj.employee.status if obj.employee else obj.status

    def get_driver_profile_id(self, obj: Driver) -> str | None:
        prof = getattr(obj.employee, "driver_profile", None) if obj.employee else None
        return str(prof.pk) if prof else None

    def get_licence_category(self, obj: Driver) -> str:
        prof = getattr(obj.employee, "driver_profile", None) if obj.employee else None
        return prof.licence_category if prof else ""

    def get_driving_experience(self, obj: Driver) -> str | None:
        prof = getattr(obj.employee, "driver_profile", None) if obj.employee else None
        if prof and prof.driving_experience is not None:
            return str(prof.driving_experience)
        return None

    def get_verification_status(self, obj: Driver) -> str:
        prof = getattr(obj.employee, "driver_profile", None) if obj.employee else None
        if prof:
            return prof.verification_status
        return "verified" if obj.licence_number else "pending_verification"

    def get_assigned_vehicle(self, obj: Driver) -> dict[str, str] | None:
        assignment = obj.assignments.select_related("vehicle").filter(is_active=True).first()
        if assignment is None:
            return None
        return {
            "id": str(assignment.vehicle_id),
            "registration_no": assignment.vehicle.registration_no,
            "vehicle_type": assignment.vehicle.vehicle_type,
        }

    def get_current_rate(self, obj: Driver) -> dict[str, str] | None:
        if not self.context.get("include_salary", False) or not obj.employee:
            return None
        latest = obj.employee.salary_rates.order_by("-effective_from").first()
        if latest is None:
            return None
        return {"rate_type": latest.rate_type, "rate_amount": str(latest.rate_amount)}


class DriverAssignmentSerializer(serializers.ModelSerializer):
    vehicle_reg = serializers.CharField(source="vehicle.registration_no", read_only=True)
    driver_name = serializers.SerializerMethodField()
    driver_code = serializers.SerializerMethodField()

    class Meta:
        model = DriverAssignment
        fields = [
            "id",
            "vehicle",
            "vehicle_reg",
            "driver",
            "driver_code",
            "driver_name",
            "start_date",
            "end_date",
            "is_exclusive",
            "is_active",
        ]
        read_only_fields = ["id", "vehicle_reg", "driver_code", "driver_name", "is_active"]

    def get_driver_name(self, obj: DriverAssignment) -> str:
        return obj.driver.employee.full_name if obj.driver.employee else obj.driver.full_name

    def get_driver_code(self, obj: DriverAssignment) -> str:
        return obj.driver.employee.employee_code if obj.driver.employee else obj.driver.driver_code


class VehicleTripSerializer(serializers.ModelSerializer):
    vehicle_reg = serializers.CharField(source="vehicle.registration_no", read_only=True)
    driver_name = serializers.SerializerMethodField()
    driver_code = serializers.SerializerMethodField()

    class Meta:
        model = VehicleTrip
        fields = [
            "id",
            "trip_no",
            "plant",
            "vehicle",
            "vehicle_reg",
            "driver",
            "driver_code",
            "driver_name",
            "trip_date",
            "origin",
            "destination",
            "start_odometer",
            "end_odometer",
            "distance_km",
            "notes",
        ]
        read_only_fields = [
            "id",
            "trip_no",
            "vehicle_reg",
            "driver_code",
            "driver_name",
            "distance_km",
        ]

    def get_driver_name(self, obj: VehicleTrip) -> str | None:
        if obj.driver is None:
            return None
        return obj.driver.employee.full_name if obj.driver.employee else obj.driver.full_name

    def get_driver_code(self, obj: VehicleTrip) -> str | None:
        if obj.driver is None:
            return None
        return obj.driver.employee.employee_code if obj.driver.employee else obj.driver.driver_code


class VehicleViewSet(ModelViewSet):
    serializer_class = VehicleSerializer
    search_fields = ["registration_no", "manufacturer", "model_name"]
    filterset_fields = ["plant", "vehicle_type", "status", "is_active"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_permissions(self):
        if self.action in ("create", "partial_update"):
            return [require_permission("fleet.manage")()]
        return [require_permission("fleet.view")()]

    def get_queryset(self):
        return scope_queryset_to_user(
            Vehicle.objects.select_related("plant").prefetch_related(
                "driver_assignments__driver__employee"
            ),
            self.request.user,  # type: ignore[arg-type]
        )

    def perform_create(self, serializer: VehicleSerializer) -> None:
        plant = serializer.validated_data["plant"]
        if plant.pk not in get_allowed_plant_ids(self.request.user):  # type: ignore[arg-type]
            raise ValidationError({"plant": "Plant not authorized."})
        serializer.save(
            organization_id=self.request.user.organization_id,  # type: ignore[union-attr]
            created_by=self.request.user,
            updated_by=self.request.user,
        )


class DriverViewSet(ModelViewSet):
    """Read & history view over single-source-of-truth Drivers backed by Employee."""

    serializer_class = DriverSerializer
    search_fields = [
        "driver_code",
        "full_name",
        "licence_number",
        "employee__employee_code",
        "employee__full_name",
        "employee__mobile_number",
    ]
    filterset_fields = ["plant", "status", "is_active"]
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        return [require_permission("fleet.view")()]

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx["include_salary"] = user_has_permission(
            self.request.user, "employees.salary_view"  # type: ignore[arg-type]
        )
        return ctx

    def get_queryset(self):
        qs = scope_queryset_to_user(
            Driver.objects.select_related(
                "plant",
                "employee",
                "employee__designation_ref",
                "employee__driver_profile",
            ).prefetch_related("assignments__vehicle", "employee__salary_rates"),
            self.request.user,  # type: ignore[arg-type]
        )
        if self.request.query_params.get("eligible_only") in ("1", "true", "yes"):
            qs = qs.filter(
                is_active=True,
                status="active",
                employee__is_active=True,
                employee__status=EmploymentStatus.ACTIVE,
                employee__designation_ref__is_driver_role=True,
                employee__driver_profile__is_active=True,
            )
        return qs

    def create(self, request: Request, *args: object, **kwargs: object) -> Response:
        raise ValidationError(
            "Drivers are created automatically from Employees. "
            "Use 'Add Employee as Driver' (POST /api/v1/employees/ with Driver designation)."
        )

    @action(detail=True, methods=["get"])
    def trips(self, request: Request, pk: str | None = None) -> Response:
        driver = self.get_object()
        trips = VehicleTrip.objects.select_related("vehicle", "driver", "driver__employee").filter(
            driver=driver
        )[:50]
        return Response({"results": VehicleTripSerializer(trips, many=True).data})

    @action(detail=True, methods=["get"], url_path="fuel-history")
    def fuel_history(self, request: Request, pk: str | None = None) -> Response:
        from apps.fuel.models import FuelTransaction
        from apps.fuel.views import FuelTxnSerializer

        driver = self.get_object()
        txns = FuelTransaction.objects.select_related("vehicle", "tank").filter(driver=driver)[:50]
        return Response({"results": FuelTxnSerializer(txns, many=True).data})


class DriverAssignmentViewSet(ModelViewSet):
    serializer_class = DriverAssignmentSerializer
    filterset_fields = ["plant", "vehicle", "driver", "is_active"]
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        if self.action == "create":
            return [require_permission("fleet.manage")()]
        return [require_permission("fleet.view")()]

    def get_queryset(self):
        return scope_queryset_to_user(
            DriverAssignment.objects.select_related("vehicle", "driver", "driver__employee"),
            self.request.user,  # type: ignore[arg-type]
        )

    def create(self, request: Request, *args: object, **kwargs: object) -> Response:
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        vehicle = ser.validated_data["vehicle"]
        driver = ser.validated_data["driver"]
        allowed = get_allowed_plant_ids(request.user)  # type: ignore[arg-type]
        if vehicle.plant_id not in allowed or driver.plant_id not in allowed:
            raise NotFound("Vehicle or driver not found.")
        try:
            obj = assign_driver_to_vehicle(
                vehicle=vehicle,
                driver=driver,
                start_date=ser.validated_data["start_date"],
                is_exclusive=ser.validated_data.get("is_exclusive", True),
                actor=request.user,
                request=request,
            )
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        return Response(DriverAssignmentSerializer(obj).data, status=status.HTTP_201_CREATED)


class VehicleTripViewSet(ModelViewSet):
    serializer_class = VehicleTripSerializer
    filterset_fields = ["plant", "vehicle", "driver", "trip_date"]
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        if self.action == "create":
            return [require_permission("fleet.manage")()]
        return [require_permission("fleet.view")()]

    def get_queryset(self):
        return scope_queryset_to_user(
            VehicleTrip.objects.select_related("vehicle", "driver", "driver__employee"),
            self.request.user,  # type: ignore[arg-type]
        )

    def perform_create(self, serializer: VehicleTripSerializer) -> None:
        plant = serializer.validated_data["plant"]
        if plant.pk not in get_allowed_plant_ids(self.request.user):  # type: ignore[arg-type]
            raise ValidationError({"plant": "Plant not authorized."})
        driver = serializer.validated_data.get("driver")
        if driver is not None:
            try:
                validate_driver_eligibility(driver=driver, require_verified_for_assignment=False)
            except DjangoValidationError as exc:
                raise ValidationError(exc.messages) from exc
        start_odo = Decimal(serializer.validated_data.get("start_odometer", "0.000"))
        end_odo = Decimal(serializer.validated_data.get("end_odometer", "0.000"))
        if end_odo < start_odo:
            raise ValidationError("End odometer cannot be less than start odometer.")
        serializer.save(
            organization_id=self.request.user.organization_id,  # type: ignore[union-attr]
            trip_no=f"TRP-{uuid.uuid4().hex[:8].upper()}",
            distance_km=end_odo - start_odo,
            created_by=self.request.user,
            updated_by=self.request.user,
        )
