"""Vehicle and machinery maintenance models."""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.fleet.models import Vehicle
from apps.organizations.models import PlantScopedModel
from common.constants import (
    MONEY_DECIMAL_PLACES,
    MONEY_MAX_DIGITS,
    QTY_DECIMAL_PLACES,
    QTY_MAX_DIGITS,
)


class MaintenanceType(models.TextChoices):
    PREVENTIVE = "preventive", "Preventive"
    CORRECTIVE = "corrective", "Corrective"
    BREAKDOWN = "breakdown", "Breakdown"
    SCHEDULED_SERVICE = "scheduled_service", "Scheduled Service"


class MaintenanceStatus(models.TextChoices):
    REPORTED = "reported", "Reported"
    APPROVED = "approved", "Approved"
    COMPLETED = "completed", "Completed"
    CANCELLED = "cancelled", "Cancelled"


class MaintenanceRecord(PlantScopedModel):
    record_no = models.CharField(max_length=48)
    vehicle = models.ForeignKey(
        Vehicle, on_delete=models.PROTECT, null=True, blank=True, related_name="maintenance_records"
    )
    asset_name = models.CharField(max_length=120, blank=True, default="")
    maintenance_type = models.CharField(max_length=24, choices=MaintenanceType.choices)
    reported_date = models.DateField(db_index=True)
    service_date = models.DateField(null=True, blank=True)
    issue_description = models.TextField()
    technician = models.CharField(max_length=120, blank=True, default="")
    labour_cost = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES, default=Decimal("0.00")
    )
    spare_part_cost = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES, default=Decimal("0.00")
    )
    total_cost = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES, default=Decimal("0.00")
    )
    downtime_hours = models.DecimalField(
        max_digits=QTY_DECIMAL_PLACES + 4,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    next_service_date = models.DateField(null=True, blank=True, db_index=True)
    next_service_hours = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES, null=True, blank=True
    )
    status = models.CharField(
        max_length=20, choices=MaintenanceStatus.choices, default=MaintenanceStatus.REPORTED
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
        db_table = "maintenance_records"
        ordering = ["-reported_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "record_no"], name="uniq_mnt_org_no"
            ),
            models.CheckConstraint(condition=Q(labour_cost__gte=0), name="mnt_labour_non_neg"),
            models.CheckConstraint(condition=Q(spare_part_cost__gte=0), name="mnt_spare_non_neg"),
            models.CheckConstraint(condition=Q(total_cost__gte=0), name="mnt_total_non_neg"),
        ]
