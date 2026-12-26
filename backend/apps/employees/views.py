from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django_filters import rest_framework as filters
from rest_framework import status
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
from apps.organizations.models import Plant

from .models import Designation, DesignationCategory, DriverProfile, Employee
from .serializers import (
    AddSalaryRateSerializer,
    DesignationSerializer,
    DriverProfileInputSerializer,
    DriverProfileSerializer,
    EmployeeCreateSerializer,
    EmployeeFullSerializer,
    EmployeePublicSerializer,
    EmployeeSalaryRateSerializer,
    EmployeeUpdateSerializer,
)
from .services import (
    add_salary_rate,
    create_employee_with_profile,
    deactivate_employee,
    generate_next_employee_code,
    seed_default_designations,
    update_driver_profile,
    update_employee_with_sync,
)


class DesignationViewSet(ModelViewSet):
    serializer_class = DesignationSerializer
    search_fields = ["code", "name"]
    filterset_fields = ["category", "is_driver_role", "is_active"]
    pagination_class = None
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_permissions(self):
        if self.action in ("create", "partial_update", "seed_defaults"):
            return [require_permission("employees.manage")()]
        return [require_permission("employees.view")()]

    def get_queryset(self):
        return Designation.objects.filter(
            organization_id=self.request.user.organization_id  # type: ignore[union-attr]
        ).order_by("name")

    def perform_create(self, serializer: DesignationSerializer) -> None:
        serializer.save(
            organization_id=self.request.user.organization_id,  # type: ignore[union-attr]
            is_system=False,
            created_by=self.request.user,
            updated_by=self.request.user,
        )

    @action(detail=False, methods=["post"], url_path="seed-defaults")
    def seed_defaults(self, request: Request) -> Response:
        created = seed_default_designations(request.user.organization)  # type: ignore[union-attr]
        return Response({"count": len(created)})


class DriverProfileViewSet(ModelViewSet):
    serializer_class = DriverProfileSerializer
    search_fields = ["employee__employee_code", "employee__full_name", "licence_number"]
    filterset_fields = ["plant", "verification_status", "is_active"]
    http_method_names = ["get", "patch", "head", "options"]

    def get_permissions(self):
        if self.action == "partial_update":
            return [require_permission("fleet.manage")()]
        return [require_permission("fleet.view")()]

    def get_queryset(self):
        qs = DriverProfile.objects.select_related("employee", "employee__designation_ref")
        return scope_queryset_to_user(qs, self.request.user)  # type: ignore[arg-type]

    def partial_update(self, request: Request, *args: object, **kwargs: object) -> Response:
        profile = self.get_object()
        ser = DriverProfileInputSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        try:
            updated = update_driver_profile(
                profile=profile,
                driver_data=ser.validated_data,
                actor=request.user,
                request=request,
            )
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        return Response(DriverProfileSerializer(updated).data)


class EmployeeFilter(filters.FilterSet):
    designation_category = filters.CharFilter(field_name="designation_ref__category")
    is_driver = filters.BooleanFilter(field_name="designation_ref__is_driver_role")

    class Meta:
        model = Employee
        fields = [
            "plant",
            "status",
            "employment_type",
            "salary_type",
            "is_active",
            "designation_ref",
            "designation_category",
            "is_driver",
        ]


class EmployeeViewSet(ModelViewSet):
    filterset_class = EmployeeFilter
    search_fields = [
        "employee_code",
        "full_name",
        "mobile_number",
        "designation",
        "designation_ref__name",
        "department",
    ]
    ordering_fields = ["employee_code", "full_name", "joining_date", "created_at"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_permissions(self):
        if self.action in ("create", "partial_update", "deactivate"):
            return [require_permission("employees.manage")()]
        if self.action == "salary_rates":
            return [require_permission("employees.salary_view")()]
        return [require_permission("employees.view")()]

    def get_queryset(self):
        qs = Employee.objects.select_related(
            "plant", "designation_ref", "driver_profile", "fleet_driver"
        ).prefetch_related("salary_rates")
        return scope_queryset_to_user(qs, self.request.user)  # type: ignore[arg-type]

    def get_object(self):
        try:
            return super().get_object()
        except Exception as exc:
            raise NotFound("Employee not found.") from exc

    def _can_view_sensitive(self) -> bool:
        user = self.request.user
        return user_has_permission(user, "employees.manage") or user_has_permission(  # type: ignore[arg-type]
            user, "employees.salary_view"  # type: ignore[arg-type]
        )

    def get_serializer_class(self):
        if self.action in ("create", "partial_update") or self._can_view_sensitive():
            return EmployeeFullSerializer
        return EmployeePublicSerializer

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx["include_salary"] = user_has_permission(
            self.request.user, "employees.salary_view"  # type: ignore[arg-type]
        )
        return ctx

    def _resolve_designation(self, data: dict[str, object]) -> Designation:
        org = self.request.user.organization  # type: ignore[union-attr]
        seed_default_designations(org)
        desig = data.get("designation_ref")
        if isinstance(desig, Designation):
            if desig.organization_id != org.pk:
                raise ValidationError({"designation_ref": "Invalid designation for organization."})
            return desig
        raw_name = str(data.get("designation", "")).strip()
        if raw_name:
            match = Designation.objects.filter(organization=org, name__iexact=raw_name).first()
            if match:
                return match
        return Designation.objects.get(organization=org, code="other")

    def create(self, request: Request, *args: object, **kwargs: object) -> Response:
        ser = EmployeeCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data

        allowed = get_allowed_plant_ids(request.user)  # type: ignore[arg-type]
        if d["plant"] not in allowed:
            raise ValidationError({"plant": "You are not authorized for the selected plant."})
        plant = Plant.objects.get(pk=d["plant"], organization_id=request.user.organization_id)  # type: ignore[union-attr]

        desig = self._resolve_designation(d)
        assigned_vehicle = d.get("assigned_vehicle")
        if assigned_vehicle is not None and assigned_vehicle.plant_id not in allowed:
            raise ValidationError({"assigned_vehicle": "Vehicle not found in authorized plants."})

        try:
            emp = create_employee_with_profile(
                organization=request.user.organization,  # type: ignore[union-attr]
                plant=plant,
                employee_code=d.get("employee_code", ""),
                full_name=d["full_name"],
                mobile_number=d.get("mobile_number", ""),
                address=d.get("address", ""),
                designation=desig,
                department=d.get("department", "Operations"),
                employment_type=d["employment_type"],
                salary_type=d["salary_type"],
                joining_date=d["joining_date"],
                exit_date=d.get("exit_date"),
                status=d["status"],
                emergency_contact=d.get("emergency_contact", ""),
                notes=d.get("notes", ""),
                initial_rate_amount=d.get("initial_rate_amount"),
                initial_overtime_hourly_rate=d.get("initial_overtime_hourly_rate", 0),
                salary_effective_from=d.get("salary_effective_from"),
                driver_data=d.get("driver_profile"),
                assigned_vehicle=assigned_vehicle,
                actor=request.user,
                request=request,
            )
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc

        return Response(
            EmployeeFullSerializer(emp, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    def partial_update(self, request: Request, *args: object, **kwargs: object) -> Response:
        emp = self.get_object()
        ser = EmployeeUpdateSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        d = dict(ser.validated_data)
        driver_data = d.pop("driver_profile", None)
        try:
            updated = update_employee_with_sync(
                employee=emp,
                validated_data=d,
                actor=request.user,
                driver_data=driver_data,
                request=request,
            )
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        return Response(
            EmployeeFullSerializer(updated, context=self.get_serializer_context()).data
        )

    @action(detail=False, methods=["get"], url_path="next-code")
    def next_code(self, request: Request) -> Response:
        code = generate_next_employee_code(request.user.organization)  # type: ignore[union-attr]
        return Response({"employee_code": code})

    @action(detail=False, methods=["get"], url_path="summary-counts")
    def summary_counts(self, request: Request) -> Response:
        qs = self.get_queryset()
        plant_id = request.query_params.get("plant")
        if plant_id:
            qs = qs.filter(plant_id=plant_id)
        active_qs = qs.filter(is_active=True)
        return Response(
            {
                "total": qs.count(),
                "active": active_qs.count(),
                "inactive": qs.filter(is_active=False).count(),
                "drivers": active_qs.filter(designation_ref__is_driver_role=True).count(),
                "helpers": active_qs.filter(
                    designation_ref__category=DesignationCategory.HELPER
                ).count(),
                "operators": active_qs.filter(
                    designation_ref__category=DesignationCategory.OPERATOR
                ).count(),
                "other_staff": active_qs.filter(
                    designation_ref__category__in=[
                        DesignationCategory.STAFF,
                        DesignationCategory.OTHER,
                    ]
                ).count(),
            }
        )

    @action(detail=True, methods=["post"])
    def deactivate(self, request: Request, pk: str | None = None) -> Response:
        emp = self.get_object()
        reason = str(request.data.get("reason", ""))
        deactivate_employee(employee=emp, actor=request.user, reason=reason, request=request)
        return Response(EmployeeFullSerializer(emp, context=self.get_serializer_context()).data)

    @action(detail=True, methods=["post"], url_path="convert-to-monthly")
    def convert_to_monthly(self, request: Request, pk: str | None = None) -> Response:
        """Admin-reviewed conversion of a legacy daily-wage employee to Monthly Salary.

        Never auto-converts daily wage figures; requires explicit monthly_salary & effective_from.
        """
        emp = self.get_object()
        raw_amount = request.data.get("monthly_salary")
        raw_eff = request.data.get("effective_from")
        reason = str(request.data.get("reason", "Admin-reviewed conversion to monthly salary"))
        if not raw_amount or not raw_eff:
            raise ValidationError("monthly_salary and effective_from are required.")
        try:
            monthly_amt = Decimal(str(raw_amount))
            if monthly_amt <= 0:
                raise ValueError
            from datetime import date as dt_date

            eff_date = dt_date.fromisoformat(str(raw_eff))
        except Exception as exc:
            raise ValidationError("Invalid monthly_salary or effective_from date.") from exc

        from .models import SalaryType

        try:
            add_salary_rate(
                employee=emp,
                rate_type=SalaryType.MONTHLY,
                rate_amount=monthly_amt,
                effective_from=eff_date,
                reason=reason,
                actor=request.user,
                request=request,
            )
            emp.salary_type = SalaryType.MONTHLY
            emp.updated_by = request.user
            emp.save(update_fields=["salary_type", "updated_by", "updated_at"])
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        return Response(EmployeeFullSerializer(emp, context=self.get_serializer_context()).data)

    @action(detail=True, methods=["get", "post"], url_path="salary-rates")
    def salary_rates(self, request: Request, pk: str | None = None) -> Response:
        emp = self.get_object()
        if request.method == "GET":
            rates = emp.salary_rates.order_by("-effective_from")
            return Response(EmployeeSalaryRateSerializer(rates, many=True).data)

        serializer = AddSalaryRateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            rate = add_salary_rate(
                employee=emp,
                rate_type=serializer.validated_data["rate_type"],
                rate_amount=serializer.validated_data["rate_amount"],
                overtime_hourly_rate=serializer.validated_data["overtime_hourly_rate"],
                effective_from=serializer.validated_data["effective_from"],
                reason=serializer.validated_data["reason"],
                actor=request.user,
                request=request,
            )
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        return Response(EmployeeSalaryRateSerializer(rate).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get"])
    def summary(self, request: Request, pk: str | None = None) -> Response:
        emp = self.get_object()
        profile_cls = self.get_serializer_class()
        payload: dict[str, object] = {
            "employee": profile_cls(emp, context=self.get_serializer_context()).data,
            "attendance_count": emp.attendance_records.count(),
        }
        if user_has_permission(request.user, "employees.salary_view"):  # type: ignore[arg-type]
            payload["salary_rates"] = EmployeeSalaryRateSerializer(
                emp.salary_rates.order_by("-effective_from")[:12], many=True
            ).data
        return Response(payload)
