"""Live DB-backed executive dashboard selectors (zero hardcoded metrics)."""
from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from django.db.models import F, Sum

from apps.attendance.models import Attendance, AttendanceStatus
from apps.employees.models import Employee, EmploymentStatus
from apps.finance.cashflow import compute_cash_flow_summary
from apps.finance.models import JournalEntry
from apps.fleet.models import Vehicle, VehicleStatus
from apps.fuel.models import FuelTank, FuelTransaction, FuelTxnType
from apps.inventory.models import StockBalance
from apps.maintenance.models import MaintenanceRecord
from apps.payroll.models import PayrollRecord, PayrollStatus, SalaryPayment
from apps.production.models import ProductionRecord, ProductionStatus
from common.constants import round_money, round_qty


def _dec(val: Any) -> Decimal:
    return Decimal(val or "0")


def compute_dashboard_summary(
    *,
    organization_id: UUID,
    plant_ids: set[UUID],
    date_from: date | None = None,
    date_to: date | None = None,
    include_finance: bool = False,
) -> dict[str, Any]:
    today = date.today()
    month_start = today.replace(day=1)
    d_from = date_from or (today - timedelta(days=13))
    d_to = date_to or today

    emp_qs = Employee.objects.filter(
        organization_id=organization_id,
        plant_id__in=plant_ids,
        is_active=True,
        status=EmploymentStatus.ACTIVE,
    )
    att_today = Attendance.objects.filter(
        organization_id=organization_id, plant_id__in=plant_ids, attendance_date=today
    )
    veh_qs = Vehicle.objects.filter(
        organization_id=organization_id, plant_id__in=plant_ids, is_active=True
    )
    prod_qs = ProductionRecord.objects.filter(
        organization_id=organization_id,
        plant_id__in=plant_ids,
        status=ProductionStatus.APPROVED,
    )
    sb_qs = StockBalance.objects.select_related("material").filter(
        organization_id=organization_id, plant_id__in=plant_ids
    )
    fuel_qs = FuelTransaction.objects.filter(
        organization_id=organization_id,
        plant_id__in=plant_ids,
        txn_type__in=[FuelTxnType.DIRECT_EXTERNAL, FuelTxnType.INTERNAL_DISPENSE],
    )

    today_prod = round_qty(
        _dec(prod_qs.filter(production_date=today).aggregate(s=Sum("finished_qty_produced"))["s"])
    )
    monthly_prod = round_qty(
        _dec(
            prod_qs.filter(production_date__gte=month_start).aggregate(
                s=Sum("finished_qty_produced")
            )["s"]
        )
    )
    diesel_today = round_qty(
        _dec(fuel_qs.filter(txn_date=today).aggregate(s=Sum("quantity_litres"))["s"])
    )
    low_stock_count = sb_qs.filter(
        quantity_on_hand__lte=F("material__low_stock_threshold")
    ).count() + FuelTank.objects.filter(
        organization_id=organization_id,
        plant_id__in=plant_ids,
        is_active=True,
        current_level_l__lte=F("low_stock_threshold_l"),
    ).count()

    upcoming_mnt = MaintenanceRecord.objects.filter(
        organization_id=organization_id,
        plant_id__in=plant_ids,
        next_service_date__isnull=False,
        next_service_date__lte=today + timedelta(days=14),
    ).count()

    prod_trend = [
        {
            "date": str(row["production_date"]),
            "quantity_mt": str(round_qty(_dec(row["total"]))),
        }
        for row in prod_qs.filter(production_date__gte=d_from, production_date__lte=d_to)
        .values("production_date")
        .annotate(total=Sum("finished_qty_produced"))
        .order_by("production_date")
    ]
    diesel_trend = [
        {
            "date": str(row["txn_date"]),
            "litres": str(round_qty(_dec(row["total"]))),
        }
        for row in fuel_qs.filter(txn_date__gte=d_from, txn_date__lte=d_to)
        .values("txn_date")
        .annotate(total=Sum("quantity_litres"))
        .order_by("txn_date")
    ]
    stock_chart = [
        {
            "material": row["material__name"],
            "quantity_mt": str(round_qty(_dec(row["total"]))),
        }
        for row in sb_qs.values("material__name")
        .annotate(total=Sum("quantity_on_hand"))
        .order_by("material__name")
    ]

    result: dict[str, Any] = {
        "as_of_date": str(today),
        "operational": {
            "active_employees": emp_qs.count(),
            "present_today": att_today.filter(status=AttendanceStatus.PRESENT).count(),
            "absent_today": att_today.filter(status=AttendanceStatus.ABSENT).count(),
            "today_production_mt": str(today_prod),
            "monthly_production_mt": str(monthly_prod),
            "diesel_consumed_today_l": str(diesel_today),
            "active_vehicles": veh_qs.filter(status=VehicleStatus.ACTIVE).count(),
            "vehicles_under_maintenance": veh_qs.filter(
                status=VehicleStatus.UNDER_MAINTENANCE
            ).count(),
            "low_stock_alerts": low_stock_count,
            "upcoming_maintenance_alerts": upcoming_mnt,
        },
        "charts": {
            "production_trend": prod_trend,
            "diesel_trend": diesel_trend,
            "material_stock": stock_chart,
        },
        "financial": None,
        "recent_transactions": [],
    }

    if include_finance:
        cf_overall = compute_cash_flow_summary(
            organization_id=organization_id, plant_ids=plant_ids
        )
        cf_today = compute_cash_flow_summary(
            organization_id=organization_id,
            plant_ids=plant_ids,
            date_from=today,
            date_to=today,
        )
        pr_agg = PayrollRecord.objects.filter(
            organization_id=organization_id,
            plant_id__in=plant_ids,
            status__in=[PayrollStatus.APPROVED, PayrollStatus.PARTIALLY_PAID],
        ).aggregate(net=Sum("net_payable"), paid=Sum("paid_amount"))
        pending_sal = round_money(max(Decimal("0.00"), _dec(pr_agg["net"]) - _dec(pr_agg["paid"])))
        total_sal_paid = round_money(
            _dec(
                SalaryPayment.objects.filter(
                    organization_id=organization_id, plant_id__in=plant_ids, status="confirmed"
                ).aggregate(s=Sum("amount"))["s"]
            )
        )
        monthly_diesel_exp = round_money(
            _dec(fuel_qs.filter(txn_date__gte=month_start).aggregate(s=Sum("total_cost"))["s"])
        )

        result["financial"] = {
            "pending_salaries": str(pending_sal),
            "total_salary_paid": str(total_sal_paid),
            "monthly_diesel_expense": str(monthly_diesel_exp),
            "today_cash_in": cf_today["cash_inflows"],
            "today_cash_out": cf_today["cash_outflows"],
            "operating_cash_surplus_deficit": cf_overall["operating_cash_surplus_deficit"],
            "revenue_accrued": cf_overall["revenue_accrued"],
            "expenses_accrued": cf_overall["expenses_accrued"],
            "customer_receivables": cf_overall["customer_receivables"],
            "supplier_payables": cf_overall["supplier_payables"],
        }
        result["recent_transactions"] = [
            {
                "id": str(je.pk),
                "entry_no": je.entry_no,
                "entry_date": str(je.entry_date),
                "description": je.description,
                "source_type": je.source_type or "manual",
                "status": je.status,
            }
            for je in JournalEntry.objects.filter(
                organization_id=organization_id, plant_id__in=plant_ids
            ).order_by("-created_at")[:10]
        ]

    return result
