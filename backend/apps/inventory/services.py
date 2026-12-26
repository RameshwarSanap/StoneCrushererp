"""Transactional stock ledger services preventing negative inventory (AC-05, AC-06)."""
from decimal import Decimal
from typing import Any

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.services import log_audit_event
from apps.organizations.models import Organization
from common.constants import round_qty

from .models import (
    AdjustmentStatus,
    Material,
    MaterialCategory,
    MovementType,
    StockAdjustmentRequest,
    StockBalance,
    StockMovement,
    StorageLocation,
)

DEFAULT_MATERIALS: list[tuple[str, str, str, str]] = [
    ("AGG-06", "6 mm Aggregate", MaterialCategory.AGGREGATE, "MT"),
    ("AGG-10", "10 mm Aggregate", MaterialCategory.AGGREGATE, "MT"),
    ("AGG-20", "20 mm Aggregate", MaterialCategory.AGGREGATE, "MT"),
    ("AGG-40", "40 mm Aggregate", MaterialCategory.AGGREGATE, "MT"),
    ("DUST", "Stone Dust", MaterialCategory.DUST, "MT"),
    ("MSAND", "M-Sand", MaterialCategory.SAND, "MT"),
    ("GSB", "GSB", MaterialCategory.GSB, "MT"),
    ("RAW", "Raw Stone", MaterialCategory.RAW, "MT"),
]


class InsufficientStockError(Exception):
    """Raised when an outgoing stock movement would result in negative inventory (AC-06)."""


def seed_default_materials(organization: Organization) -> list[Material]:
    created: list[Material] = []
    for code, name, category, unit in DEFAULT_MATERIALS:
        mat, _ = Material.objects.get_or_create(
            organization=organization,
            code=code,
            defaults={"name": name, "category": category, "base_unit": unit},
        )
        created.append(mat)
    return created


def apply_stock_movement(
    *,
    storage_location: StorageLocation,
    material: Material,
    movement_type: str,
    quantity_delta: Decimal,
    actor: Any,
    source_type: str = "",
    source_id: str = "",
    reason: str = "",
    request: Any | None = None,
) -> StockMovement:
    """Atomically append a StockMovement and update the locked StockBalance projection.

    Never allows negative inventory (`balance_after < 0` raises InsufficientStockError).
    """
    delta = round_qty(Decimal(quantity_delta))
    if delta == 0:
        raise ValidationError("Stock movement quantity cannot be zero.")
    if storage_location.organization_id != material.organization_id:
        raise ValidationError("Storage location and material must belong to the same organization.")

    with transaction.atomic():
        balance, _ = StockBalance.objects.select_for_update().get_or_create(
            storage_location=storage_location,
            material=material,
            defaults={
                "organization": storage_location.organization,
                "plant": storage_location.plant,
                "quantity_on_hand": Decimal("0.000"),
            },
        )
        new_balance = round_qty(balance.quantity_on_hand + delta)
        if new_balance < 0:
            raise InsufficientStockError(
                f"Available stock for {material.name} ({balance.quantity_on_hand} "
                f"{material.base_unit}) is less than requested deduction ({abs(delta)} "
                f"{material.base_unit})."
            )

        movement = StockMovement.objects.create(
            organization=storage_location.organization,
            plant=storage_location.plant,
            storage_location=storage_location,
            material=material,
            movement_type=movement_type,
            quantity_delta=delta,
            balance_after=new_balance,
            source_type=source_type,
            source_id=str(source_id) if source_id else "",
            reason=reason.strip(),
            created_by=actor if actor and getattr(actor, "is_authenticated", False) else None,
            updated_by=actor if actor and getattr(actor, "is_authenticated", False) else None,
        )
        balance.quantity_on_hand = new_balance
        balance.updated_by = actor if actor and getattr(actor, "is_authenticated", False) else None
        balance.save(update_fields=["quantity_on_hand", "updated_by", "updated_at"])

        log_audit_event(
            action=f"inventory.{movement_type}",
            entity_type="stock_movement",
            entity_id=str(movement.pk),
            actor=actor,
            organization=storage_location.organization,
            plant=storage_location.plant,
            new_values={
                "material": material.code,
                "location": storage_location.code,
                "delta": str(delta),
                "balance_after": str(new_balance),
            },
            reason=reason,
            request=request,
        )
    return movement


def review_stock_adjustment(
    *,
    adjustment: StockAdjustmentRequest,
    approve: bool,
    actor: Any,
    request: Any | None = None,
) -> StockAdjustmentRequest:
    with transaction.atomic():
        adj = StockAdjustmentRequest.objects.select_for_update().get(pk=adjustment.pk)
        if adj.status != AdjustmentStatus.PENDING:
            raise ValidationError("Adjustment request has already been reviewed.")
        if adj.requested_by_id == actor.pk:
            raise PermissionDenied("Self-approval of stock adjustments is not permitted.")

        adj.status = AdjustmentStatus.APPROVED if approve else AdjustmentStatus.REJECTED
        adj.reviewed_by = actor
        adj.reviewed_at = timezone.now()
        adj.updated_by = actor
        adj.save(update_fields=["status", "reviewed_by", "reviewed_at", "updated_by", "updated_at"])

        if approve:
            apply_stock_movement(
                storage_location=adj.storage_location,
                material=adj.material,
                movement_type=MovementType.ADJUSTMENT,
                quantity_delta=adj.quantity_delta,
                actor=actor,
                source_type="stock_adjustment",
                source_id=str(adj.pk),
                reason=adj.reason,
                request=request,
            )
    return adj
