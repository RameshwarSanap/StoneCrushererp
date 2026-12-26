"""Employee master, structured Designations, DriverProfile, and salary rate history.

Privacy note (data minimization): Aadhaar, PAN, and banking identifiers are
deliberately NOT stored unless an approved business requirement mandates them.
"""
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import models
from django.db.models import F, Q

from apps.organizations.models import PlantScopedModel
from common.constants import MONEY_DECIMAL_PLACES, MONEY_MAX_DIGITS
from common.models import SoftDeactivatableModel, TimestampedModel, UUIDModel


class EmploymentType(models.TextChoices):
    PERMANENT = "permanent", "Permanent"
    TEMPORARY = "temporary", "Temporary"
    CONTRACT = "contract", "Contract"
    DAILY_WAGE = "daily_wage", "Daily Wage"


class SalaryType(models.TextChoices):
    MONTHLY = "monthly", "Monthly"
    DAILY_WAGE = "daily_wage", "Daily Wage"


class EmploymentStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    ON_LEAVE = "on_leave", "On Leave"
    INACTIVE = "inactive", "Inactive"
    SEPARATED = "separated", "Separated"


class DesignationCategory(models.TextChoices):
    DRIVER = "driver", "Driver"
    HELPER = "helper", "Helper"
    OPERATOR = "operator", "Operator"
    STAFF = "staff", "Staff"
    OTHER = "other", "Other"


class DriverVerificationStatus(models.TextChoices):
    PENDING_VERIFICATION = "pending_verification", "Pending Verification"
    VERIFIED = "verified", "Verified"
    SUSPENDED = "suspended", "Suspended"
    INACTIVE = "inactive", "Inactive"


class Designation(UUIDModel, TimestampedModel, SoftDeactivatableModel):
    """Structured organization-scoped job designation.

    Uses stable `code` and boolean `is_driver_role` rather than string comparisons.
    """

    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="designations",
    )
    code = models.CharField(max_length=48)
    name = models.CharField(max_length=100)
    category = models.CharField(
        max_length=20,
        choices=DesignationCategory.choices,
        default=DesignationCategory.OTHER,
        db_index=True,
    )
    is_driver_role = models.BooleanField(default=False, db_index=True)
    is_system = models.BooleanField(default=False)

    class Meta:
        db_table = "designations"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "code"],
                name="uniq_designation_org_code",
            ),
            models.CheckConstraint(condition=~Q(code=""), name="desig_code_not_empty"),
            models.CheckConstraint(condition=~Q(name=""), name="desig_name_not_empty"),
        ]
        indexes = [
            models.Index(fields=["organization", "is_active"], name="idx_desig_org_active"),
        ]

    def __str__(self) -> str:
        return self.name


class Employee(PlantScopedModel, SoftDeactivatableModel):
    employee_code = models.CharField(max_length=32)
    full_name = models.CharField(max_length=160, db_index=True)
    mobile_number = models.CharField(max_length=20, blank=True, default="")
    address = models.TextField(blank=True, default="")
    designation_ref = models.ForeignKey(
        Designation,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="employees",
    )
    # Kept synchronized with designation_ref.name for backward compatibility & legacy data safety.
    designation = models.CharField(max_length=100, blank=True, default="")
    department = models.CharField(max_length=100, blank=True, default="Operations")
    employment_type = models.CharField(
        max_length=20,
        choices=EmploymentType.choices,
        default=EmploymentType.PERMANENT,
    )
    salary_type = models.CharField(
        max_length=20,
        choices=SalaryType.choices,
        default=SalaryType.MONTHLY,
    )
    joining_date = models.DateField()
    exit_date = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=20,
        choices=EmploymentStatus.choices,
        default=EmploymentStatus.ACTIVE,
        db_index=True,
    )
    emergency_contact = models.CharField(max_length=100, blank=True, default="")
    notes = models.TextField(blank=True, default="")

    class Meta:
        db_table = "employees"
        ordering = ["employee_code"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "employee_code"],
                name="uniq_employee_org_code",
            ),
            models.CheckConstraint(condition=~Q(employee_code=""), name="emp_code_not_empty"),
        ]
        indexes = [
            models.Index(fields=["plant", "status"], name="idx_emp_plant_status"),
            models.Index(fields=["organization", "is_active"], name="idx_emp_org_active"),
            models.Index(fields=["plant", "designation_ref"], name="idx_emp_plant_desig"),
        ]

    @property
    def is_driver(self) -> bool:
        return bool(self.designation_ref_id and self.designation_ref.is_driver_role)

    def __str__(self) -> str:
        return f"{self.employee_code} — {self.full_name}"


class DriverProfile(PlantScopedModel, SoftDeactivatableModel):
    """Authoritative driver-specific profile linked 1:1 to Employee (single source of truth).

    Never duplicates name, mobile number, salary, or attendance data.
    """

    employee = models.OneToOneField(
        Employee,
        on_delete=models.PROTECT,
        related_name="driver_profile",
    )
    licence_number = models.CharField(max_length=64, blank=True, default="")
    licence_category = models.CharField(max_length=32, blank=True, default="")
    licence_expiry_date = models.DateField(null=True, blank=True, db_index=True)
    driving_experience = models.DecimalField(
        max_digits=4, decimal_places=1, null=True, blank=True
    )
    verification_status = models.CharField(
        max_length=24,
        choices=DriverVerificationStatus.choices,
        default=DriverVerificationStatus.PENDING_VERIFICATION,
        db_index=True,
    )
    notes = models.TextField(blank=True, default="")

    class Meta:
        db_table = "driver_profiles"
        ordering = ["employee__employee_code"]
        constraints = [
            models.CheckConstraint(
                condition=Q(driving_experience__isnull=True) | Q(driving_experience__gte=0),
                name="drv_prof_exp_non_neg",
            ),
        ]
        indexes = [
            models.Index(fields=["plant", "is_active"], name="idx_drv_prof_plant_active"),
        ]

    def __str__(self) -> str:
        return f"DriverProfile({self.employee.employee_code})"


class EmployeeSalaryRate(UUIDModel):
    """Append-only effective-dated salary/wage rate history.

    Historical rates must never be overwritten so payroll stays auditable.
    """

    employee = models.ForeignKey(
        Employee,
        on_delete=models.PROTECT,
        related_name="salary_rates",
    )
    rate_type = models.CharField(max_length=20, choices=SalaryType.choices)
    rate_amount = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS,
        decimal_places=MONEY_DECIMAL_PLACES,
    )
    overtime_hourly_rate = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS,
        decimal_places=MONEY_DECIMAL_PLACES,
        default=Decimal("0.00"),
    )
    effective_from = models.DateField(db_index=True)
    effective_to = models.DateField(null=True, blank=True)
    reason = models.CharField(max_length=255, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "employee_salary_rates"
        ordering = ["-effective_from"]
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "effective_from"],
                name="uniq_salary_rate_emp_from",
            ),
            models.CheckConstraint(condition=Q(rate_amount__gt=0), name="salary_rate_positive"),
            models.CheckConstraint(
                condition=Q(overtime_hourly_rate__gte=0), name="salary_ot_rate_non_neg"
            ),
            models.CheckConstraint(
                condition=Q(effective_to__isnull=True) | Q(effective_to__gte=F("effective_from")),
                name="salary_rate_valid_range",
            ),
        ]
        indexes = [
            models.Index(
                fields=["employee", "-effective_from"], name="idx_salary_rate_emp_from_desc"
            ),
        ]

    def delete(self, *args: object, **kwargs: object) -> tuple[int, dict[str, int]]:
        raise PermissionDenied("Salary rate history cannot be deleted.")

    def __str__(self) -> str:
        return f"{self.employee.employee_code}: ₹{self.rate_amount} from {self.effective_from}"
