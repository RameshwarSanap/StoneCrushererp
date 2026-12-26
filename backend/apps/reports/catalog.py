"""Catalog of all 17 authorized backend reports."""
from datetime import date
from typing import Any
from uuid import UUID

from apps.attendance.models import Attendance
from apps.audit.models import AuditLog
from apps.finance.cashflow import compute_cash_flow_summary
from apps.finance.models import CashTransaction
from apps.fuel.models import FuelTank, FuelTransaction
from apps.inventory.models import StockBalance
from apps.maintenance.models import MaintenanceRecord
from apps.payroll.models import PayrollRecord, SalaryPayment
from apps.production.models import ProductionRecord
from apps.sales.models import Dispatch, Invoice

# report_key -> (title, required_permission)
REPORT_CATALOG: dict[str, tuple[str, str]] = {
    "daily_plant_summary": ("Daily Plant Summary", "reports.ops"),
    "attendance": ("Employee Attendance Report", "reports.ops"),
    "monthly_payroll": ("Monthly Payroll Report", "reports.finance"),
    "payment_history": ("Employee Payment History", "reports.finance"),
    "pending_salary": ("Pending Salary Report", "reports.finance"),
    "vehicle_diesel": ("Vehicle-Wise Diesel Report", "reports.ops"),
    "diesel_stock": ("Diesel Stock Report", "reports.ops"),
    "production": ("Production Report", "reports.ops"),
    "material_stock": ("Material Stock Report", "reports.ops"),
    "sales": ("Sales Report", "reports.finance"),
    "dispatch": ("Dispatch Report", "reports.ops"),
    "income_expense": ("Income & Expense Report", "reports.finance"),
    "cash_flow": ("Cash Flow Report", "reports.finance"),
    "customer_outstanding": ("Customer Outstanding Report", "reports.finance"),
    "supplier_outstanding": ("Supplier Outstanding Report", "reports.finance"),
    "maintenance": ("Maintenance Report", "reports.ops"),
    "audit": ("Audit Report", "audit.view"),
}


def generate_report_table(
    *,
    report_type: str,
    organization_id: UUID,
    plant_ids: set[UUID],
    date_from: date | None = None,
    date_to: date | None = None,
) -> tuple[str, list[str], list[list[Any]]]:
    title = REPORT_CATALOG[report_type][0]

    if report_type == "attendance":
        qs = Attendance.objects.select_related("employee", "plant").filter(
            organization_id=organization_id, plant_id__in=plant_ids
        )
        if date_from:
            qs = qs.filter(attendance_date__gte=date_from)
        if date_to:
            qs = qs.filter(attendance_date__lte=date_to)
        rows = [
            [
                str(r.attendance_date),
                r.plant.code,
                r.employee.employee_code,
                r.employee.full_name,
                r.status,
                str(r.payable_units),
                str(r.overtime_hours),
            ]
            for r in qs[:2000]
        ]
        return title, ["Date", "Plant", "Emp Code", "Name", "Status", "Units", "OT Hrs"], rows

    if report_type in ("monthly_payroll", "pending_salary"):
        qs = PayrollRecord.objects.select_related("employee", "payroll_period").filter(
            organization_id=organization_id, plant_id__in=plant_ids
        )
        if report_type == "pending_salary":
            qs = qs.filter(status__in=["approved", "partially_paid"])
        rows = [
            [
                f"{r.payroll_period.year}-{r.payroll_period.month:02d}",
                r.employee.employee_code,
                r.employee.full_name,
                str(r.gross_earnings),
                str(r.net_payable),
                str(r.paid_amount),
                str(r.pending_amount),
                r.status,
            ]
            for r in qs[:2000]
        ]
        return (
            title,
            ["Period", "Emp Code", "Name", "Gross", "Net", "Paid", "Pending", "Status"],
            rows,
        )

    if report_type == "payment_history":
        qs = SalaryPayment.objects.select_related("employee").filter(
            organization_id=organization_id, plant_id__in=plant_ids
        )
        rows = [
            [
                str(p.payment_date),
                p.employee.employee_code,
                p.employee.full_name,
                str(p.amount),
                p.payment_method,
                p.reference_no,
                p.status,
            ]
            for p in qs[:2000]
        ]
        return title, ["Date", "Emp Code", "Name", "Amount", "Method", "Ref", "Status"], rows

    if report_type == "vehicle_diesel":
        qs = FuelTransaction.objects.select_related("vehicle").filter(
            organization_id=organization_id, plant_id__in=plant_ids
        )
        rows = [
            [
                str(t.txn_date),
                t.txn_type,
                t.vehicle.registration_no if t.vehicle else "Tank",
                str(t.quantity_litres),
                str(t.price_per_litre),
                str(t.total_cost),
            ]
            for t in qs[:2000]
        ]
        return title, ["Date", "Type", "Vehicle", "Litres", "Rate", "Total Cost"], rows

    if report_type == "diesel_stock":
        qs = FuelTank.objects.select_related("plant").filter(
            organization_id=organization_id, plant_id__in=plant_ids
        )
        rows = [
            [t.plant.code, t.code, t.name, str(t.current_level_l), str(t.capacity_l)]
            for t in qs
        ]
        return title, ["Plant", "Tank Code", "Name", "Level (L)", "Capacity (L)"], rows

    if report_type == "daily_plant_summary":
        from decimal import Decimal

        from apps.payroll.models import AdvanceStatus, EmployeeAdvance, PayrollStatus
        from common.constants import round_money

        target_date = date_to or date_from or date.today()
        att_qs = Attendance.objects.filter(
            organization_id=organization_id, plant_id__in=plant_ids, attendance_date=target_date
        )
        adv_today = EmployeeAdvance.objects.select_related("employee").filter(
            organization_id=organization_id, plant_id__in=plant_ids, advance_date=target_date
        )
        pay_today = SalaryPayment.objects.select_related("employee").filter(
            organization_id=organization_id,
            plant_id__in=plant_ids,
            payment_date=target_date,
            status="confirmed",
        )
        out_sal = sum(
            (
                r.pending_amount
                for r in PayrollRecord.objects.filter(
                    organization_id=organization_id,
                    plant_id__in=plant_ids,
                    status__in=[
                        PayrollStatus.APPROVED,
                        PayrollStatus.FINALIZED,
                        PayrollStatus.PARTIALLY_PAID,
                    ],
                )
            ),
            Decimal("0.00"),
        )
        out_adv = sum(
            (
                a.remaining_amount
                for a in EmployeeAdvance.objects.filter(
                    organization_id=organization_id,
                    plant_id__in=plant_ids,
                    status__in=[AdvanceStatus.APPROVED, AdvanceStatus.PARTIALLY_RECOVERED],
                )
            ),
            Decimal("0.00"),
        )
        rows = [
            ["Attendance", f"Present ({target_date})", att_qs.filter(status="present").count()],
            ["Attendance", f"Absent ({target_date})", att_qs.filter(status="absent").count()],
            ["Attendance", f"Half-Day ({target_date})", att_qs.filter(status="half_day").count()],
            [
                "Advances",
                "Total Advances Paid Today",
                str(round_money(sum((a.amount for a in adv_today), Decimal("0.00")))),
            ],
            [
                "Salary",
                "Total Salary Paid Today",
                str(round_money(sum((p.amount for p in pay_today), Decimal("0.00")))),
            ],
            ["Balances", "Outstanding Salary Balances", str(round_money(out_sal))],
            ["Balances", "Total Outstanding Employee Advances", str(round_money(out_adv))],
        ]
        for a in adv_today[:200]:
            rows.append(
                [
                    "Advance Detail",
                    f"{a.employee.employee_code} {a.employee.full_name} ({a.payment_method})",
                    str(a.amount),
                ]
            )
        return title, ["Section", "Metric / Employee", "Value / Amount (INR)"], rows

    if report_type == "production":
        qs = ProductionRecord.objects.select_related("plant", "finished_material").filter(
            organization_id=organization_id, plant_id__in=plant_ids
        )
        if date_from:
            qs = qs.filter(production_date__gte=date_from)
        if date_to:
            qs = qs.filter(production_date__lte=date_to)
        rows = [
            [
                str(r.production_date),
                r.plant.code,
                r.record_no,
                r.finished_material.name,
                str(r.finished_qty_produced),
                str(r.operating_hours),
                r.status,
            ]
            for r in qs[:2000]
        ]
        return title, ["Date", "Plant", "Record", "Material", "Qty (MT)", "Hrs", "Status"], rows

    if report_type == "material_stock":
        qs = StockBalance.objects.select_related("plant", "storage_location", "material").filter(
            organization_id=organization_id, plant_id__in=plant_ids
        )
        rows = [
            [
                b.plant.code,
                b.storage_location.code,
                b.material.code,
                b.material.name,
                str(b.quantity_on_hand),
                b.material.base_unit,
            ]
            for b in qs
        ]
        return title, ["Plant", "Location", "Code", "Material", "On Hand", "Unit"], rows

    if report_type in ("sales", "customer_outstanding"):
        qs = Invoice.objects.select_related("customer").filter(
            organization_id=organization_id, plant_id__in=plant_ids
        )
        if report_type == "customer_outstanding":
            qs = qs.filter(status__in=["issued", "partially_paid"])
        rows = [
            [
                str(i.invoice_date),
                i.invoice_no,
                i.customer.name,
                str(i.total_amount),
                str(i.paid_amount),
                str(i.outstanding_amount),
                i.status,
            ]
            for i in qs[:2000]
        ]
        return (
            title,
            ["Date", "Invoice", "Customer", "Total", "Paid", "Outstanding", "Status"],
            rows,
        )

    if report_type == "dispatch":
        qs = Dispatch.objects.select_related("customer", "material").filter(
            organization_id=organization_id, plant_id__in=plant_ids
        )
        rows = [
            [
                str(d.dispatch_date),
                d.dispatch_no,
                d.customer.name,
                d.material.name,
                str(d.gross_weight_mt),
                str(d.tare_weight_mt),
                str(d.net_weight_mt),
                d.status,
            ]
            for d in qs[:2000]
        ]
        return (
            title,
            ["Date", "Dispatch", "Customer", "Material", "Gross", "Tare", "Net", "Status"],
            rows,
        )

    if report_type == "income_expense":
        qs = CashTransaction.objects.select_related("account").filter(
            organization_id=organization_id, plant_id__in=plant_ids
        )
        rows = [
            [str(t.txn_date), t.txn_type, t.category, t.account.name, str(t.amount), t.status]
            for t in qs[:2000]
        ]
        return title, ["Date", "Type", "Category", "Account", "Amount", "Status"], rows

    if report_type in ("cash_flow", "supplier_outstanding"):
        cf = compute_cash_flow_summary(
            organization_id=organization_id,
            plant_ids=plant_ids,
            date_from=date_from,
            date_to=date_to,
        )
        rows = [[k.replace("_", " ").title(), v] for k, v in cf.items()]
        return title, ["Metric", "Amount (INR)"], rows

    if report_type == "maintenance":
        qs = MaintenanceRecord.objects.select_related("vehicle").filter(
            organization_id=organization_id, plant_id__in=plant_ids
        )
        rows = [
            [
                str(m.reported_date),
                m.record_no,
                m.vehicle.registration_no if m.vehicle else m.asset_name,
                m.maintenance_type,
                str(m.total_cost),
                m.status,
            ]
            for m in qs[:2000]
        ]
        return title, ["Date", "Record", "Asset", "Type", "Total Cost", "Status"], rows

    # audit
    qs = AuditLog.objects.select_related("actor").filter(organization_id=organization_id)
    rows = [
        [
            str(a.created_at),
            a.action,
            a.entity_type,
            a.actor.email if a.actor else "",
            a.request_id,
        ]
        for a in qs[:2000]
    ]
    return title, ["Timestamp", "Action", "Entity", "Actor", "Request ID"], rows
