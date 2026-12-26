"""Organization, Plant, and OrganizationSettings models."""
from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from common.constants import MONEY_DECIMAL_PLACES, MONEY_MAX_DIGITS
from common.models import SoftDeactivatableModel, TimestampedModel, UUIDModel


class Organization(UUIDModel, TimestampedModel, SoftDeactivatableModel):
    name = models.CharField(max_length=160)
    slug = models.SlugField(max_length=80, unique=True)
    currency_code = models.CharField(max_length=3, default="INR")
    timezone = models.CharField(max_length=64, default="Asia/Kolkata")

    class Meta:
        db_table = "organizations"
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(condition=~Q(name=""), name="org_name_not_empty"),
        ]

    def __str__(self) -> str:
        return self.name


class OrganizationSettings(UUIDModel, TimestampedModel):
    class PayableDayPolicy(models.TextChoices):
        CALENDAR_DAYS = "calendar_days", "Calendar Days"
        FIXED_26 = "fixed_26", "Fixed 26 Working Days"
        FIXED_30 = "fixed_30", "Fixed 30 Days"
        WORKING_DAYS = "working_days", "Scheduled Working Days"

    class SalaryRoundingMode(models.TextChoices):
        TWO_DECIMAL = "two_decimal", "Nearest Paise (0.01)"
        NEAREST_RUPEE = "nearest_rupee", "Nearest Rupee (1.00)"

    organization = models.OneToOneField(
        Organization,
        on_delete=models.CASCADE,
        related_name="settings",
    )
    payable_day_policy = models.CharField(
        max_length=24,
        choices=PayableDayPolicy.choices,
        default=PayableDayPolicy.FIXED_30,
    )
    default_payable_days = models.PositiveSmallIntegerField(
        default=30,
        validators=[MinValueValidator(1), MaxValueValidator(31)],
    )
    payroll_policy_confirmed = models.BooleanField(default=False)
    weekly_off_paid = models.BooleanField(default=True)
    paid_holiday_paid = models.BooleanField(default=True)
    paid_leave_paid = models.BooleanField(default=True)
    unpaid_leave_deducted = models.BooleanField(default=True)
    half_day_deduction_factor = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        default=Decimal("0.50"),
        validators=[MinValueValidator(Decimal("0.00")), MaxValueValidator(Decimal("1.00"))],
    )
    prorate_mid_month_join = models.BooleanField(default=True)
    prorate_mid_month_exit = models.BooleanField(default=True)
    salary_rounding_mode = models.CharField(
        max_length=20,
        choices=SalaryRoundingMode.choices,
        default=SalaryRoundingMode.TWO_DECIMAL,
    )
    google_drive_salary_slips_enabled = models.BooleanField(default=False)
    mfa_required_for_admin = models.BooleanField(default=True)
    allow_future_attendance = models.BooleanField(default=False)
    high_value_expense_threshold = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS,
        decimal_places=MONEY_DECIMAL_PLACES,
        default=Decimal("25000.00"),
    )
    high_value_payroll_threshold = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS,
        decimal_places=MONEY_DECIMAL_PLACES,
        default=Decimal("100000.00"),
    )
    low_stock_alert_enabled = models.BooleanField(default=True)
    allow_unverified_driver_assignment = models.BooleanField(default=False)
    reauth_window_seconds = models.PositiveIntegerField(
        default=600,
        validators=[MinValueValidator(60), MaxValueValidator(3600)],
    )

    class Meta:
        db_table = "organization_settings"
        constraints = [
            models.CheckConstraint(
                condition=Q(default_payable_days__gte=1) & Q(default_payable_days__lte=31),
                name="org_settings_payable_days_range",
            ),
        ]

    def __str__(self) -> str:
        return f"Settings ({self.organization.name})"


class Plant(UUIDModel, TimestampedModel, SoftDeactivatableModel):
    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,
        related_name="plants",
    )
    code = models.CharField(max_length=32)
    name = models.CharField(max_length=160)
    city = models.CharField(max_length=100, blank=True, default="")
    state = models.CharField(max_length=100, blank=True, default="Maharashtra")
    address = models.TextField(blank=True, default="")
    timezone = models.CharField(max_length=64, default="Asia/Kolkata")

    class Meta:
        db_table = "plants"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "code"], name="uniq_plant_org_code"),
            models.CheckConstraint(condition=~Q(code=""), name="plant_code_not_empty"),
        ]
        indexes = [
            models.Index(fields=["organization", "is_active"], name="idx_plant_org_active"),
        ]

    def __str__(self) -> str:
        return f"{self.code} — {self.name}"


class PlantScopedModel(UUIDModel, TimestampedModel):
    """Abstract base model for every plant-owned business entity.

    Enforces consistent organization + plant scoping across Phases 3–8.
    """

    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,
        related_name="+",
    )
    plant = models.ForeignKey(
        Plant,
        on_delete=models.PROTECT,
        related_name="+",
    )

    class Meta:
        abstract = True
