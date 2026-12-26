"""Attendance records and audited correction workflow models."""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.employees.models import Employee
from apps.organizations.models import PlantScopedModel


class AttendanceStatus(models.TextChoices):
    PRESENT = "present", "Present"
    ABSENT = "absent", "Absent"
    HALF_DAY = "half_day", "Half Day"
    PAID_LEAVE = "paid_leave", "Paid Leave"
    UNPAID_LEAVE = "unpaid_leave", "Unpaid Leave"
    HOLIDAY = "holiday", "Holiday"
    WEEKLY_OFF = "weekly_off", "Weekly Off"


PAYABLE_UNITS_BY_STATUS: dict[str, Decimal] = {
    AttendanceStatus.PRESENT: Decimal("1.00"),
    AttendanceStatus.PAID_LEAVE: Decimal("1.00"),
    AttendanceStatus.HOLIDAY: Decimal("1.00"),
    AttendanceStatus.WEEKLY_OFF: Decimal("1.00"),
    AttendanceStatus.HALF_DAY: Decimal("0.50"),
    AttendanceStatus.ABSENT: Decimal("0.00"),
    AttendanceStatus.UNPAID_LEAVE: Decimal("0.00"),
}


class Attendance(PlantScopedModel):
    employee = models.ForeignKey(
        Employee,
        on_delete=models.PROTECT,
        related_name="attendance_records",
    )
    attendance_date = models.DateField(db_index=True)
    status = models.CharField(max_length=20, choices=AttendanceStatus.choices)
    payable_units = models.DecimalField(max_digits=4, decimal_places=2)
    overtime_hours = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal("0.00")
    )
    notes = models.CharField(max_length=255, blank=True, default="")
    is_locked = models.BooleanField(default=False, db_index=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "attendance"
        ordering = ["-attendance_date", "employee__employee_code"]
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "attendance_date"],
                name="uniq_attendance_employee_date",
            ),
            models.CheckConstraint(
                condition=Q(payable_units__gte=0) & Q(payable_units__lte=Decimal("1.50")),
                name="attendance_payable_units_range",
            ),
            models.CheckConstraint(
                condition=Q(overtime_hours__gte=0) & Q(overtime_hours__lte=Decimal("16.00")),
                name="attendance_overtime_range",
            ),
        ]
        indexes = [
            models.Index(fields=["plant", "attendance_date"], name="idx_att_plant_date"),
            models.Index(fields=["plant", "status"], name="idx_att_plant_status"),
        ]

    def __str__(self) -> str:
        return f"{self.employee.employee_code} {self.attendance_date}: {self.status}"


class CorrectionStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


class AttendanceCorrectionRequest(PlantScopedModel):
    attendance = models.ForeignKey(
        Attendance,
        on_delete=models.PROTECT,
        related_name="correction_requests",
    )
    requested_status = models.CharField(max_length=20, choices=AttendanceStatus.choices)
    requested_overtime_hours = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal("0.00")
    )
    reason = models.TextField()
    status = models.CharField(
        max_length=20,
        choices=CorrectionStatus.choices,
        default=CorrectionStatus.PENDING,
        db_index=True,
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "attendance_correction_requests"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["plant", "status"], name="idx_att_corr_plant_status"),
        ]

    def __str__(self) -> str:
        return f"Correction {self.attendance_id} ({self.status})"
