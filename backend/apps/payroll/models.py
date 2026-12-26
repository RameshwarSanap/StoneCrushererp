"""Payroll, immutable snapshots, employee advances, and idempotent bulk payment models."""
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q

from apps.employees.models import Employee, SalaryType
from apps.organizations.models import PlantScopedModel
from common.constants import MONEY_DECIMAL_PLACES, MONEY_MAX_DIGITS


class PayrollStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    UNDER_REVIEW = "under_review", "Under Review"
    APPROVED = "approved", "Approved"
    FINALIZED = "finalized", "Finalized"
    PARTIALLY_PAID = "partially_paid", "Partially Paid"
    PAID = "paid", "Paid"
    REVERSED = "reversed", "Reversed"


class PaymentMethod(models.TextChoices):
    CASH = "cash", "Cash"
    BANK_TRANSFER = "bank_transfer", "Bank Transfer"
    UPI = "upi", "UPI"
    CHEQUE = "cheque", "Cheque"


class PaymentStatus(models.TextChoices):
    RECORDED = "recorded", "Recorded"
    PENDING = "pending", "Pending"
    CONFIRMED = "confirmed", "Confirmed"
    FAILED = "failed", "Failed"
    REVERSED = "reversed", "Reversed"


class PayrollPeriod(PlantScopedModel):
    year = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(2000), MaxValueValidator(2100)]
    )
    month = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(12)]
    )
    status = models.CharField(
        max_length=20,
        choices=PayrollStatus.choices,
        default=PayrollStatus.DRAFT,
        db_index=True,
    )
    locked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "payroll_periods"
        ordering = ["-year", "-month"]
        constraints = [
            models.UniqueConstraint(
                fields=["plant", "year", "month"], name="uniq_payroll_period_plant_ym"
            ),
            models.CheckConstraint(
                condition=Q(month__gte=1) & Q(month__lte=12), name="payroll_month_range"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.plant.code} {self.year}-{self.month:02d}"


class PayrollRecord(PlantScopedModel):
    """Stores immutable finalized payroll snapshots (AC-09)."""

    payroll_period = models.ForeignKey(
        PayrollPeriod,
        on_delete=models.PROTECT,
        related_name="records",
    )
    employee = models.ForeignKey(
        Employee,
        on_delete=models.PROTECT,
        related_name="payroll_records",
    )
    salary_type_snapshot = models.CharField(max_length=20, choices=SalaryType.choices)
    rate_snapshot = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES
    )
    overtime_rate_snapshot = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS,
        decimal_places=MONEY_DECIMAL_PLACES,
        default=Decimal("0.00"),
    )
    payable_units_snapshot = models.DecimalField(
        max_digits=6, decimal_places=2, default=Decimal("0.00")
    )
    policy_days_snapshot = models.PositiveSmallIntegerField(default=30)
    per_day_rate_snapshot = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=4, default=Decimal("0.0000")
    )
    present_days_snapshot = models.DecimalField(
        max_digits=6, decimal_places=2, default=Decimal("0.00")
    )
    absent_days_snapshot = models.DecimalField(
        max_digits=6, decimal_places=2, default=Decimal("0.00")
    )
    half_days_snapshot = models.DecimalField(
        max_digits=6, decimal_places=2, default=Decimal("0.00")
    )
    paid_leave_days_snapshot = models.DecimalField(
        max_digits=6, decimal_places=2, default=Decimal("0.00")
    )
    unpaid_leave_days_snapshot = models.DecimalField(
        max_digits=6, decimal_places=2, default=Decimal("0.00")
    )
    weekly_off_days_snapshot = models.DecimalField(
        max_digits=6, decimal_places=2, default=Decimal("0.00")
    )
    holiday_days_snapshot = models.DecimalField(
        max_digits=6, decimal_places=2, default=Decimal("0.00")
    )
    missing_attendance_days = models.PositiveSmallIntegerField(default=0)
    overtime_hours_snapshot = models.DecimalField(
        max_digits=6, decimal_places=2, default=Decimal("0.00")
    )
    prorated_base_salary = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES, default=Decimal("0.00")
    )
    attendance_deduction = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES, default=Decimal("0.00")
    )
    earned_salary = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES, default=Decimal("0.00")
    )
    base_earnings = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES, default=Decimal("0.00")
    )
    overtime_pay = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES, default=Decimal("0.00")
    )
    allowances = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES, default=Decimal("0.00")
    )
    bonuses = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES, default=Decimal("0.00")
    )
    gross_earnings = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES, default=Decimal("0.00")
    )
    deductions_total = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES, default=Decimal("0.00")
    )
    advance_recovery_total = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES, default=Decimal("0.00")
    )
    unrecovered_advance_balance = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES, default=Decimal("0.00")
    )
    slip_no = models.CharField(max_length=64, blank=True, default="", db_index=True)
    net_payable = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES, default=Decimal("0.00")
    )
    paid_amount = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES, default=Decimal("0.00")
    )
    status = models.CharField(
        max_length=20,
        choices=PayrollStatus.choices,
        default=PayrollStatus.DRAFT,
        db_index=True,
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "payroll_records"
        ordering = ["employee__employee_code"]
        constraints = [
            models.UniqueConstraint(
                fields=["payroll_period", "employee"], name="uniq_payroll_period_employee"
            ),
            models.CheckConstraint(condition=Q(gross_earnings__gte=0), name="pr_gross_non_neg"),
            models.CheckConstraint(condition=Q(net_payable__gte=0), name="pr_net_non_neg"),
            models.CheckConstraint(condition=Q(paid_amount__gte=0), name="pr_paid_non_neg"),
            models.CheckConstraint(
                condition=Q(paid_amount__lte=F("net_payable")), name="pr_paid_lte_net"
            ),
        ]

    @property
    def pending_amount(self) -> Decimal:
        return self.net_payable - self.paid_amount


class AdvanceStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved"
    PARTIALLY_RECOVERED = "partially_recovered", "Partially Recovered"
    RECOVERED = "recovered", "Recovered"
    CANCELLED = "cancelled", "Cancelled"


class EmployeeAdvance(PlantScopedModel):
    advance_no = models.CharField(max_length=48)
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="advances")
    advance_date = models.DateField(db_index=True)
    amount = models.DecimalField(max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES)
    recovered_amount = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES, default=Decimal("0.00")
    )
    payment_method = models.CharField(
        max_length=20, choices=PaymentMethod.choices, default=PaymentMethod.CASH
    )
    reference_no = models.CharField(max_length=100, blank=True, default="")
    reason = models.CharField(max_length=255, blank=True, default="")
    idempotency_key = models.CharField(max_length=128, blank=True, default="")
    status = models.CharField(
        max_length=24, choices=AdvanceStatus.choices, default=AdvanceStatus.APPROVED
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "employee_advances"
        ordering = ["-advance_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "advance_no"], name="uniq_advance_org_no"
            ),
            models.UniqueConstraint(
                fields=["organization", "idempotency_key"],
                condition=~Q(idempotency_key=""),
                name="uniq_advance_org_idemp",
            ),
            models.CheckConstraint(condition=Q(amount__gt=0), name="adv_amount_pos"),
            models.CheckConstraint(
                condition=Q(recovered_amount__gte=0) & Q(recovered_amount__lte=F("amount")),
                name="adv_recovered_valid",
            ),
        ]

    @property
    def remaining_amount(self) -> Decimal:
        return self.amount - self.recovered_amount

    @property
    def recovery_status(self) -> str:
        if self.status == AdvanceStatus.CANCELLED:
            return "cancelled"
        if self.recovered_amount <= 0:
            return "unrecovered"
        if self.recovered_amount < self.amount:
            return "partially_recovered"
        return "recovered"


class AdvanceRecovery(models.Model):
    payroll_record = models.ForeignKey(
        PayrollRecord, on_delete=models.PROTECT, related_name="advance_recoveries"
    )
    advance = models.ForeignKey(
        EmployeeAdvance, on_delete=models.PROTECT, related_name="recoveries"
    )
    amount = models.DecimalField(max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "advance_recoveries"
        constraints = [
            models.UniqueConstraint(
                fields=["payroll_record", "advance"], name="uniq_advance_recovery_pair"
            ),
            models.CheckConstraint(condition=Q(amount__gt=0), name="adv_rec_pos"),
        ]


class PaymentBatch(PlantScopedModel):
    payroll_period = models.ForeignKey(
        PayrollPeriod, on_delete=models.PROTECT, related_name="payment_batches"
    )
    batch_no = models.CharField(max_length=48)
    payment_date = models.DateField()
    payment_method = models.CharField(max_length=20, choices=PaymentMethod.choices)
    reference_no = models.CharField(max_length=100, blank=True, default="")
    total_amount = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES
    )
    status = models.CharField(
        max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.CONFIRMED
    )
    idempotency_key = models.CharField(max_length=128)
    notes = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "payment_batches"
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "batch_no"], name="uniq_batch_org_no"
            ),
            models.UniqueConstraint(
                fields=["organization", "idempotency_key"], name="uniq_batch_org_idemp"
            ),
            models.CheckConstraint(condition=Q(total_amount__gt=0), name="batch_total_pos"),
        ]


class SalaryPayment(PlantScopedModel):
    batch = models.ForeignKey(
        PaymentBatch,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="payments",
    )
    employee = models.ForeignKey(
        Employee, on_delete=models.PROTECT, related_name="salary_payments"
    )
    payment_date = models.DateField(db_index=True)
    amount = models.DecimalField(max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES)
    payment_method = models.CharField(max_length=20, choices=PaymentMethod.choices)
    reference_no = models.CharField(max_length=100, blank=True, default="")
    status = models.CharField(
        max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.CONFIRMED
    )
    idempotency_key = models.CharField(max_length=128)
    reversal_of = models.OneToOneField(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reversed_by",
    )
    reason = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "salary_payments"
        ordering = ["-payment_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "idempotency_key"], name="uniq_salary_payment_org_idemp"
            ),
            models.CheckConstraint(condition=Q(amount__gt=0), name="sal_pay_amount_pos"),
        ]


class PaymentAllocation(models.Model):
    salary_payment = models.ForeignKey(
        SalaryPayment, on_delete=models.PROTECT, related_name="allocations"
    )
    payroll_record = models.ForeignKey(
        PayrollRecord, on_delete=models.PROTECT, related_name="payment_allocations"
    )
    amount = models.DecimalField(max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES)

    class Meta:
        db_table = "payment_allocations"
        constraints = [
            models.UniqueConstraint(
                fields=["salary_payment", "payroll_record"], name="uniq_payment_alloc_pair"
            ),
            models.CheckConstraint(condition=Q(amount__gt=0), name="pay_alloc_pos"),
        ]


class ReportUploadQueue(PlantScopedModel):
    """Local retry queue for Google Drive daily & monthly report bundles.

    Stores target folder structure & failure retries so core payroll operates offline
    and queued uploads never fail silently.
    """

    class UploadStatus(models.TextChoices):
        QUEUED = "queued", "Queued (Pending Credentials / Retry)"
        COMPLETED = "completed", "Uploaded"
        FAILED = "failed", "Failed (Retry Needed)"

    category = models.CharField(max_length=48, db_index=True)
    folder_path = models.CharField(max_length=255)
    file_name = models.CharField(max_length=160)
    mime_type = models.CharField(max_length=120, default="application/pdf")
    size_bytes = models.PositiveIntegerField(default=0)
    status = models.CharField(
        max_length=20, choices=UploadStatus.choices, default=UploadStatus.QUEUED, db_index=True
    )
    retry_count = models.PositiveSmallIntegerField(default=0)
    last_error = models.CharField(max_length=255, blank=True, default="")
    reference_period = models.CharField(max_length=20, blank=True, default="")

    class Meta:
        db_table = "report_upload_queue"
        ordering = ["-created_at"]
