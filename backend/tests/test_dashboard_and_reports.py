"""Phase 9 tests: Live Executive Dashboard, 17-Report Catalog & AC-15 Formula Injection."""
import io
from datetime import date
from decimal import Decimal

import pytest
from django.core.management import call_command
from openpyxl import load_workbook
from rest_framework.test import APIClient

from apps.accounts.models import Role, RoleCode, User, UserPlantRole
from apps.employees.models import Employee
from apps.inventory.models import Material, MovementType, StorageLocation
from apps.inventory.services import apply_stock_movement, seed_default_materials
from apps.organizations.models import Organization, OrganizationSettings, Plant
from apps.reports.exporters import build_xlsx_report, sanitize_excel_cell
from apps.sales.models import Customer, Invoice
from apps.sales.services import issue_invoice


@pytest.fixture
def p9_env(db):
    call_command("seed_rbac")
    roles = {r.code: r for r in Role.objects.all()}

    org = Organization.objects.create(name="Metro Crushers", slug="metro-crushers")
    OrganizationSettings.objects.create(organization=org)
    plant = Plant.objects.create(organization=org, code="P1", name="Main")

    owner = User.objects.create_user(
        email="owner@metro.test", password="StrongPassword!123", full_name="Owner", organization=org
    )
    UserPlantRole.objects.create(user=owner, plant=plant, role=roles[RoleCode.OWNER])

    supervisor = User.objects.create_user(
        email="sup@metro.test", password="StrongPassword!123", full_name="Sup", organization=org
    )
    UserPlantRole.objects.create(user=supervisor, plant=plant, role=roles[RoleCode.SUPERVISOR])

    Employee.objects.create(
        organization=org,
        plant=plant,
        employee_code="E1",
        full_name="Test Worker",
        joining_date=date(2026, 1, 1),
    )
    seed_default_materials(org)
    agg = Material.objects.get(organization=org, code="AGG-20")
    yard = StorageLocation.objects.create(organization=org, plant=plant, code="Y1", name="Yard")
    apply_stock_movement(
        storage_location=yard,
        material=agg,
        movement_type=MovementType.OPENING,
        quantity_delta=Decimal("100.000"),
        actor=owner,
    )
    cust = Customer.objects.create(organization=org, code="C1", name="=cmd|'/C calc'!A0")
    inv = Invoice.objects.create(
        organization=org,
        plant=plant,
        invoice_no="INV-1",
        customer=cust,
        invoice_date=date.today(),
        subtotal=Decimal("12000.00"),
        total_amount=Decimal("12000.00"),
    )
    issue_invoice(invoice=inv, actor=owner)

    return {"org": org, "plant": plant, "owner": owner, "supervisor": supervisor}


def test_ac15_sanitize_excel_cell_and_workbook():
    assert sanitize_excel_cell("=cmd|'/C calc'!A0") == "'=cmd|'/C calc'!A0"
    assert sanitize_excel_cell("+SUM(A1:A2)") == "'+SUM(A1:A2)"
    assert sanitize_excel_cell("-1+1") == "'-1+1"
    assert sanitize_excel_cell("@HYPERLINK('http://evil')") == "'@HYPERLINK('http://evil')"
    assert sanitize_excel_cell("Safe Text") == "Safe Text"
    assert sanitize_excel_cell(123.45) == 123.45

    blob = build_xlsx_report(
        title="Test",
        headers=["Customer", "Amount"],
        rows=[["=1+1", 500]],
    )
    wb = load_workbook(io.BytesIO(blob))
    ws = wb.active
    assert ws["A2"].value == "'=1+1"
    assert ws["B2"].value == 500


@pytest.mark.django_db
def test_dashboard_reconciles_and_masks_financial_kpis_for_supervisor(p9_env):
    owner_client = APIClient()
    owner_client.force_authenticate(user=p9_env["owner"])
    res = owner_client.get(f"/api/v1/dashboard/summary/?plant={p9_env['plant'].pk}")
    assert res.status_code == 200
    assert res.data["operational"]["active_employees"] == 1
    assert res.data["financial"]["customer_receivables"] == "12000.00"
    assert res.data["financial"]["revenue_accrued"] == "12000.00"
    assert res.data["financial"]["today_cash_in"] == "0.00"

    # Reconciles with cash flow API
    cf = owner_client.get(f"/api/v1/finance/cash-flow/?plant={p9_env['plant'].pk}")
    assert cf.data["customer_receivables"] == res.data["financial"]["customer_receivables"]

    # Supervisor sees operational KPIs, NEVER financial KPIs
    sup_client = APIClient()
    sup_client.force_authenticate(user=p9_env["supervisor"])
    sup_res = sup_client.get(f"/api/v1/dashboard/summary/?plant={p9_env['plant'].pk}")
    assert sup_res.status_code == 200
    assert sup_res.data["operational"]["active_employees"] == 1
    assert sup_res.data["financial"] is None


@pytest.mark.django_db
def test_report_authorization_and_sanitized_xlsx_pdf_exports(p9_env):
    owner_client = APIClient()
    owner_client.force_authenticate(user=p9_env["owner"])

    cat = owner_client.get("/api/v1/reports/")
    assert cat.status_code == 200
    assert len(cat.data["results"]) == 17

    # Export sales report containing malicious customer name '=cmd|...'
    xlsx_res = owner_client.post("/api/v1/reports/sales/export/?export_format=xlsx")
    assert xlsx_res.status_code == 200
    assert xlsx_res.content.startswith(b"PK")
    wb = load_workbook(io.BytesIO(xlsx_res.content))
    ws = wb.active
    assert ws["C2"].value == "'=cmd|'/C calc'!A0"

    pdf_res = owner_client.post("/api/v1/reports/material_stock/export/?export_format=pdf")
    assert pdf_res.status_code == 200
    assert pdf_res.content.startswith(b"%PDF")

    # Supervisor blocked from payroll & audit reports
    sup_client = APIClient()
    sup_client.force_authenticate(user=p9_env["supervisor"])
    sup_exp = sup_client.post("/api/v1/reports/monthly_payroll/export/?export_format=xlsx")
    assert sup_exp.status_code == 403
    assert sup_client.get("/api/v1/reports/audit/").status_code == 403
