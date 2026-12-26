"""Material master, StorageLocation, row-locked StockBalance, and append-only StockMovement."""
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import models
from django.db.models import Q

from apps.organizations.models import PlantScopedModel
from common.constants import QTY_DECIMAL_PLACES, QTY_MAX_DIGITS
from common.models import SoftDeactivatableModel, TimestampedModel, UUIDModel


class MaterialCategory(models.TextChoices):
    RAW = "raw", "Raw Stone / Boulder"
    AGGREGATE = "aggregate", "Aggregate"
    DUST = "dust", "Stone Dust"
    SAND = "sand", "M-Sand / P-Sand"
    GSB = "gsb", "GSB"
    OTHER = "other", "Other"


class Material(UUIDModel, TimestampedModel, SoftDeactivatableModel):
    organization = models.ForeignKey(
        "organizations.Organization", on_delete=models.PROTECT, related_name="materials"
    )
    code = models.CharField(max_length=32)
    name = models.CharField(max_length=120)
    category = models.CharField(
        max_length=20, choices=MaterialCategory.choices, default=MaterialCategory.AGGREGATE
    )
    base_unit = models.CharField(max_length=16, default="MT")
    low_stock_threshold = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES, default=Decimal("50.000")
    )

    class Meta:
        db_table = "materials"
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "code"], name="uniq_material_org_code"
            ),
            models.CheckConstraint(
                condition=Q(low_stock_threshold__gte=0), name="mat_low_thresh_non_neg"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} — {self.name}"


class StorageLocation(PlantScopedModel, SoftDeactivatableModel):
    code = models.CharField(max_length=32)
    name = models.CharField(max_length=120)

    class Meta:
        db_table = "storage_locations"
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(fields=["plant", "code"], name="uniq_loc_plant_code"),
        ]

    def __str__(self) -> str:
        return f"{self.plant.code}:{self.code} — {self.name}"


class StockBalance(PlantScopedModel):
    """Derived projection row locked via SELECT ... FOR UPDATE on every movement."""

    storage_location = models.ForeignKey(
        StorageLocation, on_delete=models.PROTECT, related_name="stock_balances"
    )
    material = models.ForeignKey(
        Material, on_delete=models.PROTECT, related_name="stock_balances"
    )
    quantity_on_hand = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES, default=Decimal("0.000")
    )

    class Meta:
        db_table = "stock_balances"
        constraints = [
            models.UniqueConstraint(
                fields=["storage_location", "material"], name="uniq_stock_bal_loc_mat"
            ),
            models.CheckConstraint(
                condition=Q(quantity_on_hand__gte=0), name="stock_bal_non_negative"
            ),
        ]
        indexes = [models.Index(fields=["plant", "material"], name="idx_sb_plant_mat")]


class MovementType(models.TextChoices):
    OPENING = "opening", "Opening Stock"
    PRODUCTION_IN = "production_in", "Production Receipt"
    PRODUCTION_OUT = "production_out", "Production Consumption"
    PURCHASE_IN = "purchase_in", "Material Purchase"
    DISPATCH_OUT = "dispatch_out", "Sales Dispatch"
    DAMAGE = "damage", "Damaged Material"
    ADJUSTMENT = "adjustment", "Approved Adjustment"
    TRANSFER_IN = "transfer_in", "Transfer In"
    TRANSFER_OUT = "transfer_out", "Transfer Out"


class StockMovement(PlantScopedModel):
    """Authoritative append-only stock ledger (never edited or deleted)."""

    storage_location = models.ForeignKey(
        StorageLocation, on_delete=models.PROTECT, related_name="movements"
    )
    material = models.ForeignKey(
        Material, on_delete=models.PROTECT, related_name="movements"
    )
    movement_type = models.CharField(max_length=24, choices=MovementType.choices)
    quantity_delta = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES
    )
    balance_after = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES
    )
    source_type = models.CharField(max_length=40, blank=True, default="", db_index=True)
    source_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    reason = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "stock_movements"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=~Q(quantity_delta=0), name="sm_delta_non_zero"),
            models.CheckConstraint(condition=Q(balance_after__gte=0), name="sm_bal_non_neg"),
            models.UniqueConstraint(
                fields=["source_type", "source_id", "material", "movement_type"],
                condition=~Q(source_type=""),
                name="uniq_sm_source_posting",
            ),
        ]
        indexes = [
            models.Index(
                fields=["plant", "material", "-created_at"], name="idx_sm_plant_mat_ts"
            ),
        ]

    def save(self, *args: object, **kwargs: object) -> None:
        if not self._state.adding:
            raise PermissionDenied("Stock movements are append-only and cannot be modified.")
        super().save(*args, **kwargs)  # type: ignore[arg-type]

    def delete(self, *args: object, **kwargs: object) -> tuple[int, dict[str, int]]:
        raise PermissionDenied("Stock movements are append-only and cannot be deleted.")


class AdjustmentStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


class StockAdjustmentRequest(PlantScopedModel):
    storage_location = models.ForeignKey(StorageLocation, on_delete=models.PROTECT)
    material = models.ForeignKey(Material, on_delete=models.PROTECT)
    quantity_delta = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES
    )
    reason = models.TextField()
    status = models.CharField(
        max_length=16, choices=AdjustmentStatus.choices, default=AdjustmentStatus.PENDING
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "stock_adjustment_requests"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=~Q(quantity_delta=0), name="sar_delta_non_zero"),
        ]
