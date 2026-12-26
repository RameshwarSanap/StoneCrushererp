"""Phase 6 tests: Inventory Ledger & Daily Production (AC-05, AC-06)."""
from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command

from apps.accounts.models import Role, RoleCode, User, UserPlantRole
from apps.inventory.models import (
    Material,
    MovementType,
    StockAdjustmentRequest,
    StockBalance,
    StorageLocation,
)
from apps.inventory.services import (
    InsufficientStockError,
    apply_stock_movement,
    review_stock_adjustment,
    seed_default_materials,
)
from apps.organizations.models import Organization, OrganizationSettings, Plant
from apps.production.models import ProductionRecord, ProductionStatus
from apps.production.services import approve_production_record


@pytest.fixture
def p6_env(db):
    call_command("seed_rbac")
    roles = {r.code: r for r in Role.objects.all()}

    org = Organization.objects.create(name="Pune Crushers", slug="pune-crushers")
    OrganizationSettings.objects.create(organization=org)
    plant = Plant.objects.create(organization=org, code="P1", name="Main")

    owner = User.objects.create_user(
        email="owner@pune.test", password="StrongPassword!123", full_name="Owner", organization=org
    )
    UserPlantRole.objects.create(user=owner, plant=plant, role=roles[RoleCode.OWNER])

    mgr = User.objects.create_user(
        email="mgr@pune.test", password="StrongPassword!123", full_name="Mgr", organization=org
    )
    UserPlantRole.objects.create(user=mgr, plant=plant, role=roles[RoleCode.PLANT_MANAGER])

    seed_default_materials(org)
    agg20 = Material.objects.get(organization=org, code="AGG-20")
    raw = Material.objects.get(organization=org, code="RAW")
    yard = StorageLocation.objects.create(
        organization=org, plant=plant, code="YARD-A", name="Main Yard"
    )
    return {
        "org": org,
        "plant": plant,
        "owner": owner,
        "mgr": mgr,
        "agg20": agg20,
        "raw": raw,
        "yard": yard,
    }


@pytest.mark.django_db
def test_ac05_opening_plus_production_minus_dispatch_equals_120mt(p6_env):
    """AC-05: 100 MT opening + 50 MT approved production - 30 MT dispatch = 120.000 MT."""
    apply_stock_movement(
        storage_location=p6_env["yard"],
        material=p6_env["agg20"],
        movement_type=MovementType.OPENING,
        quantity_delta=Decimal("100.000"),
        actor=p6_env["owner"],
        reason="Opening balance",
    )
    prod = ProductionRecord.objects.create(
        organization=p6_env["org"],
        plant=p6_env["plant"],
        record_no="PRD-001",
        production_date=date(2026, 12, 20),
        finished_material=p6_env["agg20"],
        finished_location=p6_env["yard"],
        finished_qty_produced=Decimal("50.000"),
    )
    approve_production_record(record=prod, actor=p6_env["owner"])
    prod.refresh_from_db()
    assert prod.status == ProductionStatus.APPROVED
    assert prod.unusual_loss_flagged is False

    # Re-approving same production must fail
    with pytest.raises(ValidationError):
        approve_production_record(record=prod, actor=p6_env["owner"])

    disp_mov = apply_stock_movement(
        storage_location=p6_env["yard"],
        material=p6_env["agg20"],
        movement_type=MovementType.DISPATCH_OUT,
        quantity_delta=Decimal("-30.000"),
        actor=p6_env["owner"],
        source_type="dispatch",
        source_id="DSP-001",
    )
    bal = StockBalance.objects.get(
        storage_location=p6_env["yard"], material=p6_env["agg20"]
    )
    assert bal.quantity_on_hand == Decimal("120.000")

    # StockMovement ledger is append-only
    with pytest.raises(PermissionDenied):
        disp_mov.delete()
    with pytest.raises(PermissionDenied):
        disp_mov.reason = "tampered"
        disp_mov.save()


@pytest.mark.django_db
def test_ac06_prevents_negative_stock_on_dual_80mt_dispatches(p6_env):
    """AC-06: Two 80 MT dispatches when only 100 MT available -> second blocked."""
    apply_stock_movement(
        storage_location=p6_env["yard"],
        material=p6_env["agg20"],
        movement_type=MovementType.OPENING,
        quantity_delta=Decimal("100.000"),
        actor=p6_env["owner"],
    )
    apply_stock_movement(
        storage_location=p6_env["yard"],
        material=p6_env["agg20"],
        movement_type=MovementType.DISPATCH_OUT,
        quantity_delta=Decimal("-80.000"),
        actor=p6_env["owner"],
        source_type="dispatch",
        source_id="DSP-A",
    )
    with pytest.raises(InsufficientStockError):
        apply_stock_movement(
            storage_location=p6_env["yard"],
            material=p6_env["agg20"],
            movement_type=MovementType.DISPATCH_OUT,
            quantity_delta=Decimal("-80.000"),
            actor=p6_env["mgr"],
            source_type="dispatch",
            source_id="DSP-B",
        )
    bal = StockBalance.objects.get(
        storage_location=p6_env["yard"], material=p6_env["agg20"]
    )
    assert bal.quantity_on_hand == Decimal("20.000")


@pytest.mark.django_db
def test_production_loss_flag_and_adjustment_self_approval_blocked(p6_env):
    apply_stock_movement(
        storage_location=p6_env["yard"],
        material=p6_env["raw"],
        movement_type=MovementType.OPENING,
        quantity_delta=Decimal("200.000"),
        actor=p6_env["owner"],
    )
    prod = ProductionRecord.objects.create(
        organization=p6_env["org"],
        plant=p6_env["plant"],
        record_no="PRD-LOSS",
        production_date=date(2026, 12, 21),
        raw_material=p6_env["raw"],
        raw_location=p6_env["yard"],
        raw_qty_consumed=Decimal("100.000"),
        finished_material=p6_env["agg20"],
        finished_location=p6_env["yard"],
        finished_qty_produced=Decimal("70.000"),  # 30% loss > 10% tolerance
        loss_tolerance_pct=Decimal("10.00"),
    )
    approve_production_record(record=prod, actor=p6_env["owner"])
    prod.refresh_from_db()
    assert prod.unusual_loss_flagged is True

    raw_bal = StockBalance.objects.get(
        storage_location=p6_env["yard"], material=p6_env["raw"]
    )
    assert raw_bal.quantity_on_hand == Decimal("100.000")

    adj = StockAdjustmentRequest.objects.create(
        organization=p6_env["org"],
        plant=p6_env["plant"],
        storage_location=p6_env["yard"],
        material=p6_env["agg20"],
        quantity_delta=Decimal("-5.000"),
        reason="Moisture loss verified",
        requested_by=p6_env["mgr"],
    )
    with pytest.raises(PermissionDenied):
        review_stock_adjustment(adjustment=adj, approve=True, actor=p6_env["mgr"])
    review_stock_adjustment(adjustment=adj, approve=True, actor=p6_env["owner"])
    agg_bal = StockBalance.objects.get(
        storage_location=p6_env["yard"], material=p6_env["agg20"]
    )
    assert agg_bal.quantity_on_hand == Decimal("65.000")
