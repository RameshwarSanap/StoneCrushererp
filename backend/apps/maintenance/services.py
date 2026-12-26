"""Maintenance approval integrating once with balanced finance journal."""
from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.services import log_audit_event
from apps.finance.services import post_journal_entry, seed_default_accounts
from common.constants import round_money

from .models import MaintenanceRecord, MaintenanceStatus


def approve_maintenance_record(
    *,
    record: MaintenanceRecord,
    actor: Any,
    request: Any | None = None,
) -> MaintenanceRecord:
    with transaction.atomic():
        locked = (
            MaintenanceRecord.objects.select_for_update()
            .select_related("organization", "plant", "vehicle")
            .get(pk=record.pk)
        )
        if locked.status != MaintenanceStatus.REPORTED:
            raise ValidationError("Only reported maintenance records can be approved.")

        total = round_money(locked.labour_cost + locked.spare_part_cost)
        locked.total_cost = total
        locked.status = MaintenanceStatus.APPROVED
        locked.approved_by = actor
        locked.approved_at = timezone.now()
        locked.updated_by = actor
        locked.save(
            update_fields=[
                "total_cost",
                "status",
                "approved_by",
                "approved_at",
                "updated_by",
                "updated_at",
            ]
        )

        if total > 0:
            accts = seed_default_accounts(locked.organization)
            # Vehicle maintenance -> 5200, Plant machinery -> 5300
            exp_code = "5200" if locked.vehicle_id else "5300"
            post_journal_entry(
                organization=locked.organization,
                plant=locked.plant,
                entry_date=locked.service_date or locked.reported_date,
                description=f"Maintenance {locked.record_no}",
                lines=[
                    {"account": accts[exp_code], "debit": total},
                    {"account": accts["2000"], "credit": total},
                ],
                actor=actor,
                source_type="maintenance_record",
                source_id=str(locked.pk),
                posting_event="approved",
                request=request,
            )

        log_audit_event(
            action="maintenance.approved",
            entity_type="maintenance_record",
            entity_id=str(locked.pk),
            actor=actor,
            organization=locked.organization,
            plant=locked.plant,
            new_values={"total_cost": str(total)},
            request=request,
        )
    return locked
