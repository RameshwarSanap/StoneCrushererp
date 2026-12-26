"""Phase 7 tests: Weighbridge Dispatch (AC-14), Invoices, AR/AP & Cash Flow Separation."""
from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.accounts.models import Role, RoleCode, User, UserPlantRole
from apps.finance.cashflow import approve_cash_transaction, compute_cash_flow_summary
from apps.finance.models import CashTransaction, CashTxnType
from apps.finance.services import seed_default_accounts
from apps.inventory.models import Material, MovementType, StockBalance, StorageLocation
from apps.inventory.services import apply_stock_movement, seed_default_materials
from apps.organizations.models import Organization, OrganizationSettings, Plant
from apps.sales.models import Customer, Dispatch, DispatchStatus, Invoice, InvoiceStatus
from apps.sales.services import (
    approve_dispatch,
    calculate_net_weight,
    issue_invoice,
    record_customer_payment,
)


@pytest.fixture
def p7_env(db):
    call_command("seed_rbac")
    roles = {r.code: r for r in Role.objects.all()}

    org = Organization.objects.create(name="Nashik Aggregates", slug="nashik-agg")
    OrganizationSettings.objects.create(organization=org)
    plant = Plant.objects.create(organization=org, code="P1", name="Main")

    owner = User.objects.create_user(
        email="owner@nashik.test",
        password="StrongPassword!123",
        full_name="Owner",
        organization=org,
    )
    UserPlantRole.objects.create(user=owner, plant=plant, role=roles[RoleCode.OWNER])

    seed_default_materials(org)
    agg20 = Material.objects.get(organization=org, code="AGG-20")
    yard = StorageLocation.objects.create(
        organization=org, plant=plant, code="Y1", name="Yard 1"
    )
    apply_stock_movement(
        storage_location=yard,
        material=agg20,
        movement_type=MovementType.OPENING,
        quantity_delta=Decimal("100.000"),
        actor=owner,
    )
    cust = Customer.objects.create(
        organization=org, code="CUST-01", name="Shree Infra"
    )
    accts = seed_default_accounts(org)
    return {
        "org": org,
        "plant": plant,
        "owner": owner,
        "agg20": agg20,
        "yard": yard,
        "cust": cust,
        "accts": accts,
    }


@pytest.mark.django_db
def test_ac14_weighbridge_validation_and_dispatch_stock_deduction(p7_env):
    """AC-14: tare >= gross rejected; valid net = gross - tare deducts stock once."""
    with pytest.raises(ValidationError):
        calculate_net_weight(Decimal("12.000"), Decimal("12.000"))
    with pytest.raises(ValidationError):
        calculate_net_weight(Decimal("10.000"), Decimal("15.000"))

    client = APIClient()
    client.force_authenticate(user=p7_env["owner"])
    bad = client.post(
        "/api/v1/dispatches/",
        {
            "plant": str(p7_env["plant"].pk),
            "customer": str(p7_env["cust"].pk),
            "material": str(p7_env["agg20"].pk),
            "storage_location": str(p7_env["yard"].pk),
            "dispatch_date": "2026-12-26",
            "gross_weight_mt": "10.000",
            "tare_weight_mt": "12.000",
        },
        format="json",
    )
    assert bad.status_code == 400

    dsp = Dispatch.objects.create(
        organization=p7_env["org"],
        plant=p7_env["plant"],
        dispatch_no="DSP-001",
        customer=p7_env["cust"],
        material=p7_env["agg20"],
        storage_location=p7_env["yard"],
        dispatch_date=date(2026, 12, 26),
        gross_weight_mt=Decimal("32.500"),
        tare_weight_mt=Decimal("12.000"),
        net_weight_mt=Decimal("20.500"),
    )
    approve_dispatch(dispatch=dsp, actor=p7_env["owner"])
    dsp.refresh_from_db()
    assert dsp.status == DispatchStatus.APPROVED

    bal = StockBalance.objects.get(
        storage_location=p7_env["yard"], material=p7_env["agg20"]
    )
    assert bal.quantity_on_hand == Decimal("79.500")

    # Duplicate approval blocked
    with pytest.raises(ValidationError):
        approve_dispatch(dispatch=dsp, actor=p7_env["owner"])


@pytest.mark.django_db
def test_unpaid_invoice_never_counted_as_cash_and_cash_flow_separates_ar(p7_env):
    inv = Invoice.objects.create(
        organization=p7_env["org"],
        plant=p7_env["plant"],
        invoice_no="INV-001",
        customer=p7_env["cust"],
        invoice_date=date(2026, 12, 26),
        subtotal=Decimal("50000.00"),
        total_amount=Decimal("50000.00"),
    )
    issue_invoice(invoice=inv, actor=p7_env["owner"])
    cf1 = compute_cash_flow_summary(organization_id=p7_env["org"].pk)
    assert cf1["revenue_accrued"] == "50000.00"
    assert cf1["customer_receivables"] == "50000.00"
    assert cf1["cash_inflows"] == "0.00"  # Unpaid invoice is NOT cash!

    record_customer_payment(
        customer=p7_env["cust"],
        plant=p7_env["plant"],
        amount=Decimal("20000.00"),
        payment_date=date(2026, 12, 26),
        payment_method="bank_transfer",
        reference_no="NEFT-1",
        idempotency_key="cust-pay-1",
        actor=p7_env["owner"],
        invoice=inv,
    )
    inv.refresh_from_db()
    assert inv.status == InvoiceStatus.PARTIALLY_PAID
    assert inv.outstanding_amount == Decimal("30000.00")

    exp = CashTransaction.objects.create(
        organization=p7_env["org"],
        plant=p7_env["plant"],
        txn_no="CSH-001",
        txn_date=date(2026, 12, 26),
        txn_type=CashTxnType.EXPENSE,
        category="electricity",
        account=p7_env["accts"]["5400"],
        payment_method="cash",
        amount=Decimal("5000.00"),
        description="Plant power bill",
        idempotency_key="exp-power-1",
    )
    approve_cash_transaction(txn=exp, actor=p7_env["owner"])

    cf2 = compute_cash_flow_summary(organization_id=p7_env["org"].pk)
    assert cf2["cash_inflows"] == "20000.00"
    assert cf2["cash_outflows"] == "5000.00"
    assert cf2["operating_cash_surplus_deficit"] == "15000.00"
    assert cf2["customer_receivables"] == "30000.00"
    assert cf2["expenses_accrued"] == "5000.00"
