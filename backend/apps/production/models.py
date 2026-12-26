"""Production shifts and daily production record models."""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.employees.models import Employee
from apps.fleet.models import Vehicle
from apps.inventory.models import Material, StorageLocation
from apps.organizations.models import PlantScopedModel
from common.constants import QTY_DECIMAL_PLACES, QTY_MAX_DIGITS
from common.models import SoftDeactivatableModel


class ProductionShift(PlantScopedModel, SoftDeactivatableModel):
    code = models.CharField(max_length=24)
    name = models.CharField(max_length=80)

    class Meta:
        db_table = "production_shifts"
        constraints = [
            models.UniqueConstraint(fields=["plant", "code"], name="uniq_shift_plant_code"),
        ]

    def __str__(self) -> str:
        return f"{self.plant.code}:{self.code}"


class ProductionStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    APPROVED = "approved", "Approved"
    REVERSED = "reversed", "Reversed"


class ProductionRecord(PlantScopedModel):
    record_no = models.CharField(max_length=48)
    production_date = models.DateField(db_index=True)
    shift = models.ForeignKey(
        ProductionShift, on_delete=models.PROTECT, null=True, blank=True, related_name="records"
    )
    machine_name = models.CharField(max_length=120, blank=True, default="")
    vehicle = models.ForeignKey(
        Vehicle, on_delete=models.PROTECT, null=True, blank=True, related_name="production_records"
    )
    operator = models.ForeignKey(
        Employee, on_delete=models.PROTECT, null=True, blank=True, related_name="production_records"
    )
    raw_material = models.ForeignKey(
        Material,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="raw_production_records",
    )
    raw_location = models.ForeignKey(
        StorageLocation,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="raw_production_records",
    )
    raw_qty_consumed = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES, default=Decimal("0.000")
    )
    finished_material = models.ForeignKey(
        Material, on_delete=models.PROTECT, related_name="finished_production_records"
    )
    finished_location = models.ForeignKey(
        StorageLocation, on_delete=models.PROTECT, related_name="finished_production_records"
    )
    finished_qty_produced = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES
    )
    rejected_qty = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES, default=Decimal("0.000")
    )
    target_qty = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES, null=True, blank=True
    )
    operating_hours = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES, default=Decimal("0.000")
    )
    downtime_hours = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES, default=Decimal("0.000")
    )
    loss_tolerance_pct = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal("10.00")
    )
    unusual_loss_flagged = models.BooleanField(default=False)
    status = models.CharField(
        max_length=16, choices=ProductionStatus.choices, default=ProductionStatus.DRAFT
    )
    notes = models.TextField(blank=True, default="")
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "production_records"
        ordering = ["-production_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "record_no"], name="uniq_prod_org_no"
            ),
            models.CheckConstraint(condition=Q(finished_qty_produced__gt=0), name="prod_fin_pos"),
            models.CheckConstraint(condition=Q(raw_qty_consumed__gte=0), name="prod_raw_non_neg"),
            models.CheckConstraint(condition=Q(operating_hours__gte=0), name="prod_hrs_non_neg"),
            models.CheckConstraint(condition=Q(downtime_hours__gte=0), name="prod_down_non_neg"),
        ]
        indexes = [
            models.Index(fields=["plant", "production_date"], name="idx_prod_plant_date"),
        ]
