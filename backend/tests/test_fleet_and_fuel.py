"""Phase 5 tests: Fleet, Drivers, Diesel & Fuel (AC-04, AC-10)."""
from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db.models import Sum
from rest_framework.test import APIClient

from apps.accounts.models import Role, RoleCode, User, UserPlantRole
from apps.finance.models import JournalLine
from apps.fleet.models import Driver, Vehicle, VehicleType
from apps.fleet.services import assign_driver_to_vehicle
from apps.fuel.models import FuelInventoryMovement, FuelTank, FuelTxnType
from apps.fuel.services import calculate_vehicle_efficiency, record_fuel_transaction
from apps.organizations.models import Organization, OrganizationSettings, Plant


@pytest.fixture
def p5_env(db):
    call_command("seed_rbac")
    roles = {r.code: r for r in Role.objects.all()}

    org = Organization.objects.create(name="Kokan Crushers", slug="kokan-crushers")
    OrganizationSettings.objects.create(organization=org)
    plant = Plant.objects.create(organization=org, code="P1", name="Main")

    owner = User.objects.create_user(
        email="owner@kokan.test", password="StrongPassword!123", full_name="Owner", organization=org
    )
    UserPlantRole.objects.create(user=owner, plant=plant, role=roles[RoleCode.OWNER])

    vehicle = Vehicle.objects.create(
        organization=org,
        plant=plant,
        registration_no="MH-12-SC-1001",
        vehicle_type=VehicleType.DUMPER,
        odometer_km=Decimal("10000.000"),
    )
    v2 = Vehicle.objects.create(
        organization=org,
        plant=plant,
        registration_no="MH-12-SC-1002",
        vehicle_type=VehicleType.LOADER,
    )
    driver = Driver.objects.create(
        organization=org,
        plant=plant,
        driver_code="DRV-01",
        full_name="Mahesh Kadam",
    )
    tank = FuelTank.objects.create(
        organization=org,
        plant=plant,
        code="TANK-01",
        name="Main Diesel Tank",
        capacity_l=Decimal("5000.000"),
        current_level_l=Decimal("0.000"),
        low_stock_threshold_l=Decimal("200.000"),
    )
    return {
        "org": org,
        "plant": plant,
        "owner": owner,
        "vehicle": vehicle,
        "v2": v2,
        "driver": driver,
        "tank": tank,
    }


@pytest.mark.django_db
def test_ac04_fuel_cost_and_ac10_no_double_counting(p5_env):
    """AC-04: 50 L @ ₹95/L = ₹4,750.00.
    AC-10: Purchasing into tank + dispensing internally recognizes expense ONLY ONCE.
    """
    tank = p5_env["tank"]
    vehicle = p5_env["vehicle"]
    owner = p5_env["owner"]

    # 1. Purchase 1000 L into internal tank @ ₹95/L (asset, NOT expense yet)
    record_fuel_transaction(
        txn_date=date(2026, 12, 1),
        txn_type=FuelTxnType.TANK_PURCHASE,
        tank=tank,
        quantity_litres=Decimal("1000.000"),
        price_per_litre=Decimal("95.0000"),
        idempotency_key="tank-buy-1",
        actor=owner,
    )
    tank.refresh_from_db()
    assert tank.current_level_l == Decimal("1000.000")
    assert tank.average_cost_per_l == Decimal("95.0000")

    expense_after_buy = (
        JournalLine.objects.filter(account__code="5100").aggregate(s=Sum("debit"))["s"]
        or Decimal("0.00")
    )
    assert expense_after_buy == Decimal("0.00")

    # 2. Dispense 50 L to dumper (moves ₹4,750.00 from 1300 asset -> 5100 expense)
    disp = record_fuel_transaction(
        txn_date=date(2026, 12, 2),
        txn_type=FuelTxnType.INTERNAL_DISPENSE,
        tank=tank,
        vehicle=vehicle,
        quantity_litres=Decimal("50.000"),
        price_per_litre=Decimal("0.0000"),  # auto-uses tank weighted avg ₹95/L
        odometer_reading=Decimal("10250.000"),
        idempotency_key="disp-1",
        actor=owner,
    )
    assert disp.total_cost == Decimal("4750.00")
    tank.refresh_from_db()
    assert tank.current_level_l == Decimal("950.000")
    assert FuelInventoryMovement.objects.filter(tank=tank).count() == 2

    expense_after_disp = (
        JournalLine.objects.filter(account__code="5100").aggregate(s=Sum("debit"))["s"]
        or Decimal("0.00")
    )
    assert expense_after_disp == Decimal("4750.00")

    # 3. Attempting to dispense more than available fails (no negative tank stock)
    with pytest.raises(ValidationError):
        record_fuel_transaction(
            txn_date=date(2026, 12, 3),
            txn_type=FuelTxnType.INTERNAL_DISPENSE,
            tank=tank,
            vehicle=vehicle,
            quantity_litres=Decimal("2000.000"),
            price_per_litre=Decimal("95.0000"),
            idempotency_key="disp-too-much",
            actor=owner,
        )


@pytest.mark.django_db
def test_odometer_anomaly_flagged_and_efficiency_computed(p5_env):
    v = p5_env["vehicle"]
    owner = p5_env["owner"]

    # First baseline reading at 10,000 km (50 L)
    record_fuel_transaction(
        txn_date=date(2026, 12, 1),
        txn_type=FuelTxnType.DIRECT_EXTERNAL,
        vehicle=v,
        quantity_litres=Decimal("50.000"),
        price_per_litre=Decimal("95.0000"),
        odometer_reading=Decimal("10000.000"),
        idempotency_key="eff-1",
        actor=owner,
    )
    # Second reading at 10,200 km (50 L) -> 200 km / 50 L = 4.00 km/L
    record_fuel_transaction(
        txn_date=date(2026, 12, 2),
        txn_type=FuelTxnType.DIRECT_EXTERNAL,
        vehicle=v,
        quantity_litres=Decimal("50.000"),
        price_per_litre=Decimal("95.0000"),
        odometer_reading=Decimal("10200.000"),
        idempotency_key="eff-2",
        actor=owner,
    )
    eff = calculate_vehicle_efficiency(v)
    assert eff["km_per_litre"] == "4.00"
    assert eff["litres_per_hour"] is None  # never fabricated!

    # Lower odometer reading flagged neutrally for manual review
    drop = record_fuel_transaction(
        txn_date=date(2026, 12, 3),
        txn_type=FuelTxnType.DIRECT_EXTERNAL,
        vehicle=v,
        quantity_litres=Decimal("20.000"),
        price_per_litre=Decimal("95.0000"),
        odometer_reading=Decimal("9500.000"),
        idempotency_key="eff-drop",
        actor=owner,
    )
    assert drop.anomaly_flagged is True
    assert "fraud" not in drop.anomaly_reason.lower()
    assert "manual review" in drop.anomaly_reason.lower()


@pytest.mark.django_db
def test_exclusive_driver_assignment_conflict_and_fuel_api_idempotency(p5_env):
    assign_driver_to_vehicle(
        vehicle=p5_env["vehicle"],
        driver=p5_env["driver"],
        start_date=date(2026, 12, 1),
        is_exclusive=True,
        actor=p5_env["owner"],
    )
    with pytest.raises(ValidationError):
        assign_driver_to_vehicle(
            vehicle=p5_env["v2"],
            driver=p5_env["driver"],
            start_date=date(2026, 12, 2),
            is_exclusive=True,
            actor=p5_env["owner"],
        )

    client = APIClient()
    client.force_authenticate(user=p5_env["owner"])
    payload = {
        "txn_date": "2026-12-05",
        "txn_type": FuelTxnType.DIRECT_EXTERNAL,
        "vehicle": str(p5_env["vehicle"].pk),
        "quantity_litres": "50.000",
        "price_per_litre": "95.0000",
    }
    r1 = client.post(
        "/api/v1/fuel/transactions/", payload, format="json", HTTP_IDEMPOTENCY_KEY="fuel-idem-1"
    )
    r2 = client.post(
        "/api/v1/fuel/transactions/", payload, format="json", HTTP_IDEMPOTENCY_KEY="fuel-idem-1"
    )
    assert r1.status_code == 201
    assert r1.data["total_cost"] == "4750.00"
    assert r2["X-Idempotent-Replay"] == "true"
    assert r2.data["id"] == r1.data["id"]
