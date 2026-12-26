from decimal import Decimal

from rest_framework import serializers

from apps.fleet.models import Vehicle

from .models import (
    Designation,
    DriverProfile,
    DriverVerificationStatus,
    Employee,
    EmployeeSalaryRate,
    EmploymentStatus,
    EmploymentType,
    SalaryType,
)


class DesignationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Designation
        fields = [
            "id",
            "code",
            "name",
            "category",
            "is_driver_role",
            "is_system",
            "is_active",
        ]
        read_only_fields = ["id", "is_system"]

    def validate_code(self, value: str) -> str:
        return value.strip().lower().replace(" ", "_")


class DriverProfileInputSerializer(serializers.Serializer):
    licence_number = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )
    licence_category = serializers.CharField(
        max_length=32, required=False, allow_blank=True, default=""
    )
    licence_expiry_date = serializers.DateField(required=False, allow_null=True, default=None)
    driving_experience = serializers.DecimalField(
        max_digits=4,
        decimal_places=1,
        min_value=Decimal("0.0"),
        required=False,
        allow_null=True,
        default=None,
    )
    verification_status = serializers.ChoiceField(
        choices=DriverVerificationStatus.choices,
        required=False,
    )
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class DriverProfileSerializer(serializers.ModelSerializer):
    employee_id = serializers.UUIDField(source="employee.id", read_only=True)
    employee_code = serializers.CharField(source="employee.employee_code", read_only=True)
    full_name = serializers.CharField(source="employee.full_name", read_only=True)
    mobile_number = serializers.CharField(source="employee.mobile_number", read_only=True)
    employee_status = serializers.CharField(source="employee.status", read_only=True)

    class Meta:
        model = DriverProfile
        fields = [
            "id",
            "employee_id",
            "employee_code",
            "full_name",
            "mobile_number",
            "employee_status",
            "licence_number",
            "licence_category",
            "licence_expiry_date",
            "driving_experience",
            "verification_status",
            "is_active",
            "notes",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "employee_id",
            "employee_code",
            "full_name",
            "mobile_number",
            "employee_status",
            "is_active",
            "updated_at",
        ]


class EmployeeSalaryRateSerializer(serializers.ModelSerializer):
    class Meta:
        model = EmployeeSalaryRate
        fields = [
            "id",
            "rate_type",
            "rate_amount",
            "overtime_hourly_rate",
            "effective_from",
            "effective_to",
            "reason",
            "created_at",
        ]
        read_only_fields = ["id", "effective_to", "created_at"]


class AddSalaryRateSerializer(serializers.Serializer):
    rate_type = serializers.ChoiceField(choices=SalaryType.choices)
    rate_amount = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("0.01")
    )
    overtime_hourly_rate = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("0.00"), default=Decimal("0.00")
    )
    effective_from = serializers.DateField()
    reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class EmployeePublicSerializer(serializers.ModelSerializer):
    """Role-masked serializer for users WITHOUT salary/management permissions."""

    plant_code = serializers.CharField(source="plant.code", read_only=True)
    plant_name = serializers.CharField(source="plant.name", read_only=True)
    designation_name = serializers.CharField(
        source="designation_ref.name", read_only=True, default=""
    )
    designation_code = serializers.CharField(
        source="designation_ref.code", read_only=True, default=""
    )
    is_driver = serializers.BooleanField(read_only=True)

    class Meta:
        model = Employee
        fields = [
            "id",
            "employee_code",
            "full_name",
            "designation",
            "designation_ref",
            "designation_code",
            "designation_name",
            "is_driver",
            "department",
            "employment_type",
            "plant",
            "plant_code",
            "plant_name",
            "status",
            "is_active",
        ]
        read_only_fields = fields


class EmployeeFullSerializer(serializers.ModelSerializer):
    """Full employee serializer for authorized managers/owners/accountants."""

    plant_code = serializers.CharField(source="plant.code", read_only=True)
    plant_name = serializers.CharField(source="plant.name", read_only=True)
    designation_name = serializers.CharField(
        source="designation_ref.name", read_only=True, default=""
    )
    designation_code = serializers.CharField(
        source="designation_ref.code", read_only=True, default=""
    )
    designation_category = serializers.CharField(
        source="designation_ref.category", read_only=True, default=""
    )
    is_driver = serializers.BooleanField(read_only=True)
    current_rate = serializers.SerializerMethodField()
    driver_profile_info = serializers.SerializerMethodField()

    class Meta:
        model = Employee
        fields = [
            "id",
            "employee_code",
            "full_name",
            "mobile_number",
            "address",
            "designation",
            "designation_ref",
            "designation_code",
            "designation_name",
            "designation_category",
            "is_driver",
            "department",
            "employment_type",
            "salary_type",
            "joining_date",
            "exit_date",
            "plant",
            "plant_code",
            "plant_name",
            "status",
            "emergency_contact",
            "notes",
            "is_active",
            "current_rate",
            "driver_profile_info",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "plant_code",
            "plant_name",
            "designation_code",
            "designation_name",
            "designation_category",
            "is_driver",
            "is_active",
            "driver_profile_info",
            "created_at",
            "updated_at",
        ]

    def get_current_rate(self, obj: Employee) -> dict[str, object] | None:
        if not self.context.get("include_salary", False):
            return None
        latest = obj.salary_rates.order_by("-effective_from").first()
        if latest is None:
            return None
        return EmployeeSalaryRateSerializer(latest).data  # type: ignore[return-value]

    def get_driver_profile_info(self, obj: Employee) -> dict[str, object] | None:
        prof = getattr(obj, "driver_profile", None)
        if prof is None:
            return None
        fleet_drv = getattr(obj, "fleet_driver", None)
        return {
            "id": str(prof.pk),
            "fleet_driver_id": str(fleet_drv.pk) if fleet_drv else None,
            "licence_number": prof.licence_number,
            "licence_category": prof.licence_category,
            "licence_expiry_date": (
                str(prof.licence_expiry_date) if prof.licence_expiry_date else None
            ),
            "driving_experience": (
                str(prof.driving_experience) if prof.driving_experience is not None else None
            ),
            "verification_status": prof.verification_status,
            "is_active": prof.is_active,
            "notes": prof.notes,
        }


class EmployeeCreateSerializer(serializers.Serializer):
    """Atomic onboarding serializer (Employee + initial salary rate + optional DriverProfile)."""

    employee_code = serializers.CharField(
        max_length=32, required=False, allow_blank=True, default=""
    )
    full_name = serializers.CharField(max_length=160)
    mobile_number = serializers.CharField(
        max_length=20, required=False, allow_blank=True, default=""
    )
    address = serializers.CharField(required=False, allow_blank=True, default="")
    designation_ref = serializers.PrimaryKeyRelatedField(
        queryset=Designation.objects.all(), required=False, allow_null=True
    )
    designation = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    department = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default="Operations"
    )
    employment_type = serializers.ChoiceField(
        choices=EmploymentType.choices, default=EmploymentType.PERMANENT
    )
    salary_type = serializers.ChoiceField(choices=SalaryType.choices, default=SalaryType.MONTHLY)
    joining_date = serializers.DateField()
    exit_date = serializers.DateField(required=False, allow_null=True, default=None)

    def validate_salary_type(self, value: str) -> str:
        if value == SalaryType.DAILY_WAGE:
            raise serializers.ValidationError(
                "Daily wage salary type is disabled for new employees. "
                "All new employees use fixed Monthly Salary."
            )
        return value
    plant = serializers.UUIDField()
    status = serializers.ChoiceField(
        choices=EmploymentStatus.choices, default=EmploymentStatus.ACTIVE
    )
    emergency_contact = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    # Effective-dated initial salary
    initial_rate_amount = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0.01"),
        required=False,
        allow_null=True,
        default=None,
    )
    initial_overtime_hourly_rate = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0.00"),
        required=False,
        default=Decimal("0.00"),
    )
    salary_effective_from = serializers.DateField(required=False, allow_null=True, default=None)
    # Optional conditional driver payload
    driver_profile = DriverProfileInputSerializer(required=False, allow_null=True, default=None)
    assigned_vehicle = serializers.PrimaryKeyRelatedField(
        queryset=Vehicle.objects.all(), required=False, allow_null=True, default=None
    )


class EmployeeUpdateSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=160, required=False)
    mobile_number = serializers.CharField(max_length=20, required=False, allow_blank=True)
    address = serializers.CharField(required=False, allow_blank=True)
    designation_ref = serializers.PrimaryKeyRelatedField(
        queryset=Designation.objects.all(), required=False, allow_null=False
    )
    department = serializers.CharField(max_length=100, required=False, allow_blank=True)
    employment_type = serializers.ChoiceField(choices=EmploymentType.choices, required=False)
    salary_type = serializers.ChoiceField(choices=SalaryType.choices, required=False)
    joining_date = serializers.DateField(required=False)
    exit_date = serializers.DateField(required=False, allow_null=True)
    status = serializers.ChoiceField(choices=EmploymentStatus.choices, required=False)
    emergency_contact = serializers.CharField(max_length=100, required=False, allow_blank=True)
    notes = serializers.CharField(required=False, allow_blank=True)
    driver_profile = DriverProfileInputSerializer(required=False, allow_null=True)
