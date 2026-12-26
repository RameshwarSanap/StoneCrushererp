"""Fuel tank inventory ledger and diesel transaction models."""
from decimal import Decimal

from django.core.exceptions import PermissionDenied
from django.db import models
from django.db.models import F, Q

from apps.fleet.models import Driver, Vehicle
from apps.organizations.models import PlantScopedModel
from common.constants import (
    MONEY_DECIMAL_PLACES,
    MONEY_MAX_DIGITS,
    QTY_DECIMAL_PLACES,
    QTY_MAX_DIGITS,
    RATE_DECIMAL_PLACES,
    RATE_MAX_DIGITS,
)
from common.models import SoftDeactivatableModel, UUIDModel


class FuelTxnType(models.TextChoices):
    DIRECT_EXTERNAL = "direct_external", "Direct External Purchase"
    TANK_PURCHASE = "tank_purchase", "Internal Tank Purchase"
    INTERNAL_DISPENSE = "internal_dispense", "Internal Dispense to Vehicle"
    ADJUSTMENT = "adjustment", "Approved Adjustment"


class FuelTank(PlantScopedModel, SoftDeactivatableModel):
    code = models.CharField(max_length=32)
    name = models.CharField(max_length=120)
    capacity_l = models.DecimalField(max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES)
    current_level_l = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES, default=Decimal("0.000")
    )
    average_cost_per_l = models.DecimalField(
        max_digits=RATE_MAX_DIGITS, decimal_places=RATE_DECIMAL_PLACES, default=Decimal("0.0000")
    )
    low_stock_threshold_l = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES, default=Decimal("200.000")
    )

    class Meta:
        db_table = "fuel_tanks"
        constraints = [
            models.UniqueConstraint(fields=["plant", "code"], name="uniq_fuel_tank_plant_code"),
            models.CheckConstraint(condition=Q(capacity_l__gt=0), name="tank_cap_pos"),
            models.CheckConstraint(
                condition=Q(current_level_l__gte=0) & Q(current_level_l__lte=F("capacity_l")),
                name="tank_level_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} ({self.current_level_l} / {self.capacity_l} L)"


class FuelTransaction(PlantScopedModel):
    txn_no = models.CharField(max_length=48)
    txn_date = models.DateField(db_index=True)
    txn_type = models.CharField(max_length=24, choices=FuelTxnType.choices)
    tank = models.ForeignKey(
        FuelTank, on_delete=models.PROTECT, null=True, blank=True, related_name="transactions"
    )
    vehicle = models.ForeignKey(
        Vehicle, on_delete=models.PROTECT, null=True, blank=True, related_name="fuel_transactions"
    )
    driver = models.ForeignKey(
        Driver, on_delete=models.PROTECT, null=True, blank=True, related_name="fuel_transactions"
    )
    quantity_litres = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES
    )
    price_per_litre = models.DecimalField(
        max_digits=RATE_MAX_DIGITS, decimal_places=RATE_DECIMAL_PLACES
    )
    total_cost = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES
    )
    odometer_reading = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES, null=True, blank=True
    )
    engine_hours = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES, null=True, blank=True
    )
    supplier_name = models.CharField(max_length=120, blank=True, default="")
    invoice_ref = models.CharField(max_length=80, blank=True, default="")
    status = models.CharField(max_length=20, default="approved")
    anomaly_flagged = models.BooleanField(default=False)
    anomaly_reason = models.CharField(max_length=255, blank=True, default="")
    idempotency_key = models.CharField(max_length=128)

    class Meta:
        db_table = "fuel_transactions"
        ordering = ["-txn_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "txn_no"], name="uniq_fuel_txn_org_no"
            ),
            models.UniqueConstraint(
                fields=["organization", "idempotency_key"], name="uniq_fuel_txn_org_idemp"
            ),
            models.CheckConstraint(condition=Q(quantity_litres__gt=0), name="fuel_qty_pos"),
            models.CheckConstraint(condition=Q(price_per_litre__gte=0), name="fuel_price_non_neg"),
            models.CheckConstraint(condition=Q(total_cost__gte=0), name="fuel_cost_non_neg"),
        ]
        indexes = [
            models.Index(fields=["plant", "txn_date"], name="idx_fuel_plant_date"),
            models.Index(fields=["vehicle", "txn_date"], name="idx_fuel_vehicle_date"),
        ]


class FuelInventoryMovement(UUIDModel):
    """Append-only internal diesel tank ledger."""

    tank = models.ForeignKey(FuelTank, on_delete=models.PROTECT, related_name="movements")
    transaction = models.ForeignKey(
        FuelTransaction, on_delete=models.PROTECT, related_name="movements"
    )
    movement_kind = models.CharField(max_length=20)
    quantity_delta = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES
    )
    balance_after = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "fuel_inventory_movements"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=~Q(quantity_delta=0), name="fuel_mov_non_zero"),
            models.CheckConstraint(condition=Q(balance_after__gte=0), name="fuel_mov_bal_non_neg"),
        ]

    def delete(self, *args: object, **kwargs: object) -> tuple[int, dict[str, int]]:
        raise PermissionDenied("Fuel inventory movements are append-only.")
