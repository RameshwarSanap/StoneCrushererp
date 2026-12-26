"""Diesel & fuel services preventing negative stock and double-counted expenses (AC-04, AC-10)."""
import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.audit.services import log_audit_event
from apps.finance.services import post_journal_entry, seed_default_accounts
from apps.fleet.models import Driver, Vehicle
from apps.fleet.services import validate_driver_eligibility
from common.constants import round_money, round_qty, round_rate

from .models import FuelInventoryMovement, FuelTank, FuelTransaction, FuelTxnType


def record_fuel_transaction(
    *,
    txn_date: date,
    txn_type: str,
    quantity_litres: Decimal,
    price_per_litre: Decimal,
    idempotency_key: str,
    actor: Any,
    tank: FuelTank | None = None,
    vehicle: Vehicle | None = None,
    driver: Driver | None = None,
    odometer_reading: Decimal | None = None,
    engine_hours: Decimal | None = None,
    supplier_name: str = "",
    invoice_ref: str = "",
    payment_account_code: str = "2000",  # Accounts Payable default
    request: Any | None = None,
) -> FuelTransaction:
    """Atomically record a fuel purchase or dispense without double-counting expense.

    - `direct_external`: Dr 5100 Diesel Expense / Cr AP or Cash (no tank impact).
    - `tank_purchase`:   Dr 1300 Diesel Tank Inventory / Cr AP or Cash (increases tank level).
    - `internal_dispense`: Dr 5100 Diesel Expense / Cr 1300 Diesel Tank Inventory (decreases tank).
      Expense is recognized ONCE at dispense time, never twice!
    """
    qty = round_qty(Decimal(quantity_litres))
    if qty <= 0:
        raise ValidationError("Fuel quantity must be greater than zero.")
    unit_price = round_rate(Decimal(price_per_litre))
    if unit_price < 0:
        raise ValidationError("Price per litre cannot be negative.")

    if txn_type == FuelTxnType.TANK_PURCHASE and tank is None:
        raise ValidationError("An internal fuel tank is required for tank purchases.")
    if txn_type == FuelTxnType.DIRECT_EXTERNAL and vehicle is None:
        raise ValidationError("A vehicle or machine is required for direct external fuel.")
    if txn_type == FuelTxnType.INTERNAL_DISPENSE and (tank is None or vehicle is None):
        raise ValidationError("Both tank and vehicle are required for internal dispensing.")
    if driver is not None:
        validate_driver_eligibility(driver=driver, require_verified_for_assignment=False)

    target_plant = tank.plant if tank else vehicle.plant  # type: ignore[union-attr]
    target_org = target_plant.organization

    anomaly_flagged = False
    anomaly_reason = ""

    with transaction.atomic():
        locked_tank: FuelTank | None = None
        if tank is not None:
            locked_tank = FuelTank.objects.select_for_update().get(pk=tank.pk)

        locked_vehicle: Vehicle | None = None
        if vehicle is not None:
            locked_vehicle = Vehicle.objects.select_for_update().get(pk=vehicle.pk)
            if odometer_reading is not None:
                if odometer_reading < locked_vehicle.odometer_km:
                    anomaly_flagged = True
                    anomaly_reason = (
                        f"Odometer reading ({odometer_reading} km) is lower than previous "
                        f"({locked_vehicle.odometer_km} km) — flagged for manual review."
                    )
                else:
                    locked_vehicle.odometer_km = odometer_reading
            if engine_hours is not None:
                if engine_hours < locked_vehicle.engine_hours:
                    anomaly_flagged = True
                    anomaly_reason = (
                        f"Engine hours ({engine_hours}) lower than previous "
                        f"({locked_vehicle.engine_hours}) — flagged for manual review."
                    )
                else:
                    locked_vehicle.engine_hours = engine_hours
            locked_vehicle.save(update_fields=["odometer_km", "engine_hours", "updated_at"])

        # For internal dispense, cost using tank weighted-average cost if caller passes 0
        if txn_type == FuelTxnType.INTERNAL_DISPENSE and locked_tank is not None:
            if unit_price == 0:
                unit_price = locked_tank.average_cost_per_l
        total_cost = round_money(qty * unit_price)

        txn = FuelTransaction.objects.create(
            organization=target_org,
            plant=target_plant,
            txn_no=f"FL-{txn_date.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}",
            txn_date=txn_date,
            txn_type=txn_type,
            tank=locked_tank,
            vehicle=locked_vehicle,
            driver=driver,
            quantity_litres=qty,
            price_per_litre=unit_price,
            total_cost=total_cost,
            odometer_reading=odometer_reading,
            engine_hours=engine_hours,
            supplier_name=supplier_name.strip(),
            invoice_ref=invoice_ref.strip(),
            anomaly_flagged=anomaly_flagged,
            anomaly_reason=anomaly_reason,
            idempotency_key=idempotency_key,
            created_by=actor,
            updated_by=actor,
        )

        accts = seed_default_accounts(target_org)
        if txn_type == FuelTxnType.TANK_PURCHASE and locked_tank is not None:
            new_level = round_qty(locked_tank.current_level_l + qty)
            if new_level > locked_tank.capacity_l:
                raise ValidationError(
                    f"Tank capacity ({locked_tank.capacity_l} L) exceeded by purchase."
                )
            prev_value = locked_tank.current_level_l * locked_tank.average_cost_per_l
            new_avg = (
                round_rate((prev_value + total_cost) / new_level) if new_level > 0 else unit_price
            )
            locked_tank.current_level_l = new_level
            locked_tank.average_cost_per_l = new_avg
            locked_tank.updated_by = actor
            locked_tank.save(
                update_fields=["current_level_l", "average_cost_per_l", "updated_by", "updated_at"]
            )
            FuelInventoryMovement.objects.create(
                tank=locked_tank,
                transaction=txn,
                movement_kind="in",
                quantity_delta=qty,
                balance_after=new_level,
            )
            if total_cost > 0:
                post_journal_entry(
                    organization=target_org,
                    plant=target_plant,
                    entry_date=txn_date,
                    description=f"Diesel tank purchase {txn.txn_no} ({qty} L)",
                    lines=[
                        {"account": accts["1300"], "debit": total_cost},  # Inventory asset
                        {"account": accts[payment_account_code], "credit": total_cost},
                    ],
                    actor=actor,
                    source_type="fuel_txn",
                    source_id=str(txn.pk),
                    posting_event="tank_purchase",
                    request=request,
                )

        elif txn_type == FuelTxnType.INTERNAL_DISPENSE and locked_tank is not None:
            if locked_tank.current_level_l < qty:
                raise ValidationError(
                    f"Insufficient diesel tank stock ({locked_tank.current_level_l} L available)."
                )
            new_level = round_qty(locked_tank.current_level_l - qty)
            locked_tank.current_level_l = new_level
            locked_tank.updated_by = actor
            locked_tank.save(update_fields=["current_level_l", "updated_by", "updated_at"])
            FuelInventoryMovement.objects.create(
                tank=locked_tank,
                transaction=txn,
                movement_kind="out",
                quantity_delta=-qty,
                balance_after=new_level,
            )
            if total_cost > 0:
                post_journal_entry(
                    organization=target_org,
                    plant=target_plant,
                    entry_date=txn_date,
                    description=(
                        f"Diesel dispensed {txn.txn_no} to "
                        f"{locked_vehicle.registration_no if locked_vehicle else 'machine'}"
                    ),
                    lines=[
                        {"account": accts["5100"], "debit": total_cost},  # Expense ONCE
                        {"account": accts["1300"], "credit": total_cost},  # Reduce asset
                    ],
                    actor=actor,
                    source_type="fuel_txn",
                    source_id=str(txn.pk),
                    posting_event="internal_dispense",
                    request=request,
                )

        elif txn_type == FuelTxnType.DIRECT_EXTERNAL and total_cost > 0:
            post_journal_entry(
                organization=target_org,
                plant=target_plant,
                entry_date=txn_date,
                description=f"Direct diesel purchase {txn.txn_no} ({qty} L)",
                lines=[
                    {"account": accts["5100"], "debit": total_cost},
                    {"account": accts[payment_account_code], "credit": total_cost},
                ],
                actor=actor,
                source_type="fuel_txn",
                source_id=str(txn.pk),
                posting_event="direct_external",
                request=request,
            )

        log_audit_event(
            action="fuel.transaction_recorded",
            entity_type="fuel_transaction",
            entity_id=str(txn.pk),
            actor=actor,
            organization=target_org,
            plant=target_plant,
            new_values={
                "txn_type": txn_type,
                "quantity_litres": str(qty),
                "total_cost": str(total_cost),
                "anomaly_flagged": anomaly_flagged,
            },
            request=request,
        )
    return txn


def calculate_vehicle_efficiency(vehicle: Vehicle) -> dict[str, str | None]:
    """Calculate km/L or L/hr ONLY when reliable paired deltas exist; never fabricate."""
    txns = list(
        FuelTransaction.objects.filter(
            vehicle=vehicle,
            txn_type__in=[FuelTxnType.DIRECT_EXTERNAL, FuelTxnType.INTERNAL_DISPENSE],
        ).order_by("txn_date", "created_at")
    )
    odo_points = [t for t in txns if t.odometer_reading is not None]
    km_per_litre: str | None = None
    if len(odo_points) >= 2:
        dist = odo_points[-1].odometer_reading - odo_points[0].odometer_reading  # type: ignore[operator]
        fuel_used = sum((t.quantity_litres for t in odo_points[1:]), Decimal("0.000"))
        if dist > 0 and fuel_used > 0:
            km_per_litre = str((dist / fuel_used).quantize(Decimal("0.01")))

    hr_points = [t for t in txns if t.engine_hours is not None]
    litres_per_hour: str | None = None
    if len(hr_points) >= 2:
        hrs = hr_points[-1].engine_hours - hr_points[0].engine_hours  # type: ignore[operator]
        fuel_used = sum((t.quantity_litres for t in hr_points[1:]), Decimal("0.000"))
        if hrs > 0 and fuel_used > 0:
            litres_per_hour = str((fuel_used / hrs).quantize(Decimal("0.01")))

    return {"km_per_litre": km_per_litre, "litres_per_hour": litres_per_hour}
