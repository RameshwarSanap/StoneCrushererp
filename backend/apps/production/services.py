"""Production approval service posting raw/finished stock movements atomically (AC-05)."""
from decimal import Decimal
from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.services import log_audit_event
from apps.inventory.models import MovementType
from apps.inventory.services import apply_stock_movement

from .models import ProductionRecord, ProductionStatus


def approve_production_record(
    *,
    record: ProductionRecord,
    actor: Any,
    request: Any | None = None,
) -> ProductionRecord:
    """Atomically approve production and post stock movements (never double-posted)."""
    with transaction.atomic():
        locked = (
            ProductionRecord.objects.select_for_update()
            .select_related(
                "organization",
                "plant",
                "raw_material",
                "raw_location",
                "finished_material",
                "finished_location",
            )
            .get(pk=record.pk)
        )
        if locked.status != ProductionStatus.DRAFT:
            raise ValidationError("Only draft production records can be approved.")

        # Flag unusual production loss ONLY when raw input quantity is recorded
        unusual_loss = False
        if locked.raw_qty_consumed > 0:
            expected_min = locked.raw_qty_consumed * (
                Decimal("1.00") - (locked.loss_tolerance_pct / Decimal("100.00"))
            )
            if (locked.finished_qty_produced + locked.rejected_qty) < expected_min:
                unusual_loss = True

            if locked.raw_material and locked.raw_location:
                apply_stock_movement(
                    storage_location=locked.raw_location,
                    material=locked.raw_material,
                    movement_type=MovementType.PRODUCTION_OUT,
                    quantity_delta=-locked.raw_qty_consumed,
                    actor=actor,
                    source_type="production_record",
                    source_id=str(locked.pk),
                    reason=f"Raw consumption for {locked.record_no}",
                    request=request,
                )

        apply_stock_movement(
            storage_location=locked.finished_location,
            material=locked.finished_material,
            movement_type=MovementType.PRODUCTION_IN,
            quantity_delta=locked.finished_qty_produced,
            actor=actor,
            source_type="production_record",
            source_id=str(locked.pk),
            reason=f"Finished receipt from {locked.record_no}",
            request=request,
        )

        locked.status = ProductionStatus.APPROVED
        locked.unusual_loss_flagged = unusual_loss
        locked.approved_by = actor
        locked.approved_at = timezone.now()
        locked.updated_by = actor
        locked.save(
            update_fields=[
                "status",
                "unusual_loss_flagged",
                "approved_by",
                "approved_at",
                "updated_by",
                "updated_at",
            ]
        )

        log_audit_event(
            action="production.record_approved",
            entity_type="production_record",
            entity_id=str(locked.pk),
            actor=actor,
            organization=locked.organization,
            plant=locked.plant,
            new_values={
                "record_no": locked.record_no,
                "finished_material": locked.finished_material.code,
                "finished_qty": str(locked.finished_qty_produced),
                "unusual_loss_flagged": unusual_loss,
            },
            request=request,
        )
    return locked
