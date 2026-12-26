"""Phase 8 tests: Maintenance finance integration & deduplicated role-filtered notifications."""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.accounts.models import Role, RoleCode, User, UserPlantRole
from apps.finance.models import JournalEntry
from apps.fuel.models import FuelTank
from apps.maintenance.models import MaintenanceRecord, MaintenanceStatus, MaintenanceType
from apps.maintenance.services import approve_maintenance_record
from apps.notifications.models import Notification
from apps.notifications.services import scan_and_generate_alerts
from apps.organizations.models import Organization, OrganizationSettings, Plant
from apps.sales.models import Customer, Invoice, InvoiceStatus


@pytest.fixture
def p8_env(db):
    call_command("seed_rbac")
    roles = {r.code: r for r in Role.objects.all()}

    org = Organization.objects.create(name="Konkan Stone", slug="konkan-stone")
    OrganizationSettings.objects.create(organization=org)
    plant = Plant.objects.create(organization=org, code="P1", name="Main")

    owner = User.objects.create_user(
        email="owner@ks.test", password="StrongPassword!123", full_name="Owner", organization=org
    )
    UserPlantRole.objects.create(user=owner, plant=plant, role=roles[RoleCode.OWNER])

    supervisor = User.objects.create_user(
        email="sup@ks.test", password="StrongPassword!123", full_name="Sup", organization=org
    )
    UserPlantRole.objects.create(user=supervisor, plant=plant, role=roles[RoleCode.SUPERVISOR])

    return {"org": org, "plant": plant, "owner": owner, "supervisor": supervisor}


@pytest.mark.django_db
def test_maintenance_auto_total_and_single_expense_posting(p8_env):
    rec = MaintenanceRecord.objects.create(
        organization=p8_env["org"],
        plant=p8_env["plant"],
        record_no="MNT-001",
        asset_name="Jaw Crusher #1",
        maintenance_type=MaintenanceType.BREAKDOWN,
        reported_date=date.today(),
        issue_description="Bearing replacement",
        labour_cost=Decimal("3500.00"),
        spare_part_cost=Decimal("12500.00"),
    )
    approve_maintenance_record(record=rec, actor=p8_env["owner"])
    rec.refresh_from_db()
    assert rec.status == MaintenanceStatus.APPROVED
    assert rec.total_cost == Decimal("16000.00")
    assert (
        JournalEntry.objects.filter(
            source_type="maintenance_record", source_id=str(rec.pk)
        ).count()
        == 1
    )

    # Duplicate approval blocked
    with pytest.raises(ValidationError):
        approve_maintenance_record(record=rec, actor=p8_env["owner"])


@pytest.mark.django_db
def test_notifications_deduplicated_and_financial_alerts_hidden_from_supervisor(p8_env):
    # Low diesel tank (operational alert)
    FuelTank.objects.create(
        organization=p8_env["org"],
        plant=p8_env["plant"],
        code="T1",
        name="Tank 1",
        capacity_l=Decimal("1000.000"),
        current_level_l=Decimal("50.000"),
        low_stock_threshold_l=Decimal("200.000"),
    )
    # Overdue customer invoice (financial alert — Owner ONLY, NOT Supervisor)
    cust = Customer.objects.create(organization=p8_env["org"], code="C1", name="Test Cust")
    Invoice.objects.create(
        organization=p8_env["org"],
        plant=p8_env["plant"],
        invoice_no="INV-OVERDUE",
        customer=cust,
        invoice_date=date.today() - timedelta(days=40),
        due_date=date.today() - timedelta(days=10),
        subtotal=Decimal("25000.00"),
        total_amount=Decimal("25000.00"),
        status=InvoiceStatus.ISSUED,
    )

    first_run = scan_and_generate_alerts(p8_env["org"])
    second_run = scan_and_generate_alerts(p8_env["org"])
    assert first_run > 0
    assert second_run == 0  # strictly deduplicated!

    owner_notifs = Notification.objects.filter(recipient=p8_env["owner"])
    assert owner_notifs.filter(category="low_diesel").exists()
    assert owner_notifs.filter(category="overdue_ar").exists()

    # Supervisor sees operational alert, NEVER financial alert
    sup_client = APIClient()
    sup_client.force_authenticate(user=p8_env["supervisor"])
    res = sup_client.get("/api/v1/notifications/")
    assert res.status_code == 200
    cats = {n["category"] for n in res.data["results"]}
    assert "low_diesel" in cats
    assert "overdue_ar" not in cats
