"""Alert scanner creating deduplicated, permission-filtered operational & financial alerts."""
from datetime import date, timedelta

from django.db.models import F

from apps.accounts.models import User
from apps.accounts.selectors import user_has_permission
from apps.fleet.models import Driver, Vehicle
from apps.fuel.models import FuelTank
from apps.inventory.models import StockBalance
from apps.maintenance.models import MaintenanceRecord
from apps.organizations.models import Organization
from apps.payroll.models import PayrollRecord, PayrollStatus
from apps.sales.models import Invoice, InvoiceStatus

from .models import Notification, NotificationSeverity


def _emit(
    *,
    organization: Organization,
    plant,
    category: str,
    severity: str,
    title: str,
    message: str,
    dedupe_key: str,
    is_financial: bool = False,
    entity_type: str = "",
    entity_id: str = "",
) -> int:
    perm_needed = "notifications.finance" if is_financial else "notifications.ops"
    users = User.objects.filter(organization=organization, is_active=True)
    created_count = 0
    for user in users:
        if not user_has_permission(user, perm_needed, plant_id=plant.pk if plant else None):
            continue
        _, created = Notification.objects.get_or_create(
            recipient=user,
            dedupe_key=dedupe_key,
            defaults={
                "organization": organization,
                "plant": plant,
                "category": category,
                "severity": severity,
                "is_financial": is_financial,
                "title": title,
                "message": message,
                "entity_type": entity_type,
                "entity_id": entity_id,
            },
        )
        if created:
            created_count += 1
    return created_count


def scan_and_generate_alerts(organization: Organization) -> int:
    today = date.today()
    soon_30 = today + timedelta(days=30)
    soon_14 = today + timedelta(days=14)
    total = 0

    # 1. Low material stock
    for sb in StockBalance.objects.select_related("material", "plant").filter(
        organization=organization, quantity_on_hand__lte=F("material__low_stock_threshold")
    ):
        total += _emit(
            organization=organization,
            plant=sb.plant,
            category="low_stock",
            severity=NotificationSeverity.WARNING,
            title=f"Low stock: {sb.material.name}",
            message=(
                f"{sb.material.name} at {sb.plant.code} is at "
                f"{sb.quantity_on_hand} {sb.material.base_unit}."
            ),
            dedupe_key=f"low_stock:{sb.pk}:{today}",
            entity_type="stock_balance",
            entity_id=str(sb.pk),
        )

    # 2. Low diesel tank stock
    for tank in FuelTank.objects.select_related("plant").filter(
        organization=organization,
        is_active=True,
        current_level_l__lte=F("low_stock_threshold_l"),
    ):
        total += _emit(
            organization=organization,
            plant=tank.plant,
            category="low_diesel",
            severity=NotificationSeverity.CRITICAL,
            title=f"Low diesel: {tank.code}",
            message=f"Diesel tank {tank.name} is at {tank.current_level_l} L.",
            dedupe_key=f"low_diesel:{tank.pk}:{today}",
            entity_type="fuel_tank",
            entity_id=str(tank.pk),
        )

    # 3. Expiring vehicle insurance
    for v in Vehicle.objects.select_related("plant").filter(
        organization=organization,
        is_active=True,
        insurance_expiry__isnull=False,
        insurance_expiry__lte=soon_30,
    ):
        total += _emit(
            organization=organization,
            plant=v.plant,
            category="doc_expiry",
            severity=NotificationSeverity.WARNING,
            title=f"Insurance expiring: {v.registration_no}",
            message=f"Insurance for {v.registration_no} expires on {v.insurance_expiry}.",
            dedupe_key=f"veh_ins:{v.pk}:{v.insurance_expiry}",
            entity_type="vehicle",
            entity_id=str(v.pk),
        )

    # 4. Expiring driver licences
    for d in Driver.objects.select_related("plant").filter(
        organization=organization,
        is_active=True,
        licence_expiry__isnull=False,
        licence_expiry__lte=soon_30,
    ):
        total += _emit(
            organization=organization,
            plant=d.plant,
            category="licence_expiry",
            severity=NotificationSeverity.WARNING,
            title=f"Licence expiring: {d.full_name}",
            message=f"Driver licence for {d.full_name} expires on {d.licence_expiry}.",
            dedupe_key=f"drv_lic:{d.pk}:{d.licence_expiry}",
            entity_type="driver",
            entity_id=str(d.pk),
        )

    # 5. Upcoming maintenance
    for m in MaintenanceRecord.objects.select_related("plant").filter(
        organization=organization,
        next_service_date__isnull=False,
        next_service_date__lte=soon_14,
    ):
        total += _emit(
            organization=organization,
            plant=m.plant,
            category="maintenance_due",
            severity=NotificationSeverity.INFO,
            title=f"Maintenance due: {m.record_no}",
            message=f"Scheduled service due on {m.next_service_date}.",
            dedupe_key=f"mnt_due:{m.pk}:{m.next_service_date}",
            entity_type="maintenance_record",
            entity_id=str(m.pk),
        )

    # 6. Pending approved salaries (FINANCIAL — hidden from Supervisors)
    pending_pr = PayrollRecord.objects.select_related("plant", "employee").filter(
        organization=organization,
        status__in=[PayrollStatus.APPROVED, PayrollStatus.PARTIALLY_PAID],
        paid_amount__lt=F("net_payable"),
    )
    for pr in pending_pr[:50]:
        total += _emit(
            organization=organization,
            plant=pr.plant,
            category="pending_salary",
            severity=NotificationSeverity.WARNING,
            title=f"Pending salary: {pr.employee.employee_code}",
            message=f"Pending balance ₹{pr.pending_amount} for {pr.employee.full_name}.",
            dedupe_key=f"pending_sal:{pr.pk}:{today}",
            is_financial=True,
            entity_type="payroll_record",
            entity_id=str(pr.pk),
        )

    # 7. Overdue customer receivables (FINANCIAL — hidden from Supervisors)
    overdue_invs = Invoice.objects.select_related("plant", "customer").filter(
        organization=organization,
        status__in=[InvoiceStatus.ISSUED, InvoiceStatus.PARTIALLY_PAID],
        due_date__isnull=False,
        due_date__lt=today,
        paid_amount__lt=F("total_amount"),
    )
    for inv in overdue_invs[:50]:
        total += _emit(
            organization=organization,
            plant=inv.plant,
            category="overdue_ar",
            severity=NotificationSeverity.CRITICAL,
            title=f"Overdue invoice: {inv.invoice_no}",
            message=f"₹{inv.outstanding_amount} overdue from {inv.customer.name}.",
            dedupe_key=f"overdue_ar:{inv.pk}:{today}",
            is_financial=True,
            entity_type="invoice",
            entity_id=str(inv.pk),
        )

    return total
