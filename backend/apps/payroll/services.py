"""Monthly payroll calculation, policy engine, advance ledger & idempotent payment services."""
import calendar
import uuid
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.attendance.models import Attendance, AttendanceStatus
from apps.attendance.services import lock_attendance_period
from apps.audit.services import log_audit_event
from apps.employees.models import Employee, SalaryType
from apps.employees.services import get_effective_rate
from apps.finance.services import post_journal_entry, reverse_journal_entry, seed_default_accounts
from apps.organizations.models import OrganizationSettings
from common.constants import round_money

from .models import (
    AdvanceRecovery,
    AdvanceStatus,
    EmployeeAdvance,
    PaymentAllocation,
    PaymentBatch,
    PaymentMethod,
    PaymentStatus,
    PayrollPeriod,
    PayrollRecord,
    PayrollStatus,
    ReportUploadQueue,
    SalaryPayment,
)

FINALIZED_STATUSES = (
    PayrollStatus.APPROVED,
    PayrollStatus.FINALIZED,
    PayrollStatus.PARTIALLY_PAID,
    PayrollStatus.PAID,
)


def _round_policy_money(amount: Decimal, rounding_mode: str = "two_decimal") -> Decimal:
    if rounding_mode == OrganizationSettings.SalaryRoundingMode.NEAREST_RUPEE:
        return amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP).quantize(Decimal("0.01"))
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _policy_days_for_period(
    org_settings: OrganizationSettings | None, year: int, month: int
) -> int:
    cal_days = calendar.monthrange(year, month)[1]
    if org_settings is None:
        return cal_days
    policy = org_settings.payable_day_policy
    if policy == OrganizationSettings.PayableDayPolicy.FIXED_26:
        return 26
    if policy == OrganizationSettings.PayableDayPolicy.FIXED_30:
        return 30
    if policy == OrganizationSettings.PayableDayPolicy.WORKING_DAYS:
        return int(org_settings.default_payable_days)
    return cal_days


def _cash_or_bank_code(method: str) -> str:
    return "1000" if method == PaymentMethod.CASH else "1010"


def _eligible_employees_for_period(period: PayrollPeriod):
    """Active employees plus employees who joined <= month_end and exited >= month_start."""
    last_day = calendar.monthrange(period.year, period.month)[1]
    start_date = date(period.year, period.month, 1)
    end_date = date(period.year, period.month, last_day)
    return (
        Employee.objects.select_related("designation_ref")
        .filter(
            organization_id=period.organization_id,
            plant_id=period.plant_id,
            joining_date__lte=end_date,
        )
        .filter(
            Q(is_active=True)
            | Q(exit_date__gte=start_date)
        )
    )


def get_missing_attendance_report(period: PayrollPeriod) -> dict[str, Any]:
    """Identify unmarked dates per eligible employee without ever treating them as absent."""
    last_day = calendar.monthrange(period.year, period.month)[1]
    start_date = date(period.year, period.month, 1)
    end_date = date(period.year, period.month, last_day)
    today = timezone.now().date()
    check_until = min(end_date, today)

    employees = list(_eligible_employees_for_period(period).order_by("employee_code"))
    att_rows = Attendance.objects.filter(
        organization_id=period.organization_id,
        plant_id=period.plant_id,
        attendance_date__gte=start_date,
        attendance_date__lte=check_until,
    ).values_list("employee_id", "attendance_date")
    marked_by_emp: dict[Any, set[date]] = {}
    for emp_id, dt in att_rows:
        marked_by_emp.setdefault(emp_id, set()).add(dt)

    missing_items: list[dict[str, Any]] = []
    total_missing_days = 0
    for emp in employees:
        eff_start = max(start_date, emp.joining_date)
        eff_end = min(check_until, emp.exit_date) if emp.exit_date else check_until
        if eff_start > eff_end:
            continue
        marked = marked_by_emp.get(emp.pk, set())
        missing_dates: list[str] = []
        cursor = eff_start
        while cursor <= eff_end:
            if cursor not in marked:
                missing_dates.append(str(cursor))
            cursor += timedelta(days=1)
        if missing_dates:
            total_missing_days += len(missing_dates)
            missing_items.append(
                {
                    "employee_id": str(emp.pk),
                    "employee_code": emp.employee_code,
                    "full_name": emp.full_name,
                    "missing_count": len(missing_dates),
                    "missing_dates": missing_dates,
                }
            )
    return {
        "period_id": str(period.pk),
        "year": period.year,
        "month": period.month,
        "checked_until": str(check_until),
        "employees_with_missing": len(missing_items),
        "total_missing_days": total_missing_days,
        "items": missing_items,
    }


def _compute_monthly_applicable_base(
    *,
    emp: Employee,
    start_date: date,
    end_date: date,
    cal_days: int,
    policy_days: int,
    org_settings: OrganizationSettings | None,
) -> tuple[Decimal, Decimal, Decimal]:
    """Compute exact (applicable_base_salary, latest_monthly_rate, per_day_rate).

    Handles:
    - Full month at a single monthly rate => applicable_base == monthly_rate.
    - Mid-month join / exit proration when enabled.
    - Mid-month salary revisions (exact day-by-day Decimal sum / calc_days).
    """
    prorate_join = org_settings.prorate_mid_month_join if org_settings else True
    prorate_exit = org_settings.prorate_mid_month_exit if org_settings else True

    eff_start = max(start_date, emp.joining_date) if prorate_join else start_date
    eff_end = (
        min(end_date, emp.exit_date)
        if (prorate_exit and emp.exit_date and emp.exit_date <= end_date)
        else end_date
    )
    if eff_start > eff_end:
        return Decimal("0.00"), Decimal("0.00"), Decimal("0.0000")

    rates = list(
        emp.salary_rates.filter(effective_from__lte=end_date).order_by("effective_from")
    )
    if not rates:
        return Decimal("0.00"), Decimal("0.00"), Decimal("0.0000")

    latest_rate = rates[-1]
    is_full_month = eff_start == start_date and eff_end == end_date

    # Check if a single rate governs the whole effective window
    active_days_count = (eff_end - eff_start).days + 1
    first_day_rate = get_effective_rate(emp, eff_start)
    has_mid_change = any(eff_start < r.effective_from <= eff_end for r in rates)

    if is_full_month and not has_mid_change and first_day_rate is not None:
        monthly_amt = first_day_rate.rate_amount
        per_day = (monthly_amt / Decimal(policy_days)).quantize(
            Decimal("0.0001"), rounding=ROUND_HALF_UP
        )
        return monthly_amt, monthly_amt, per_day

    if not has_mid_change and first_day_rate is not None:
        monthly_amt = first_day_rate.rate_amount
        per_day = (monthly_amt / Decimal(policy_days)).quantize(
            Decimal("0.0001"), rounding=ROUND_HALF_UP
        )
        denom = Decimal(cal_days)
        applicable = (monthly_amt * Decimal(active_days_count) / denom).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        return applicable, monthly_amt, per_day

    # Day-by-day slice for mid-month salary change
    denom = Decimal(cal_days)
    total_acc = Decimal("0")
    cursor = eff_start
    while cursor <= eff_end:
        r = get_effective_rate(emp, cursor)
        if r is not None:
            total_acc += r.rate_amount / denom
        cursor += timedelta(days=1)
    applicable = total_acc.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    per_day = (latest_rate.rate_amount / Decimal(policy_days)).quantize(
        Decimal("0.0001"), rounding=ROUND_HALF_UP
    )
    return applicable, latest_rate.rate_amount, per_day


def _outstanding_advances_for_employee(emp: Employee) -> list[EmployeeAdvance]:
    return list(
        EmployeeAdvance.objects.filter(
            employee=emp,
            status__in=[AdvanceStatus.APPROVED, AdvanceStatus.PARTIALLY_RECOVERED],
        ).order_by("advance_date", "created_at")
    )


def generate_payroll_period(
    *,
    period: PayrollPeriod,
    actor: Any,
    employee_ids: set[Any] | None = None,
    request: Any | None = None,
) -> list[PayrollRecord]:
    """Generate/refresh DRAFT payroll snapshots using strict attendance-based math.

    Confirmed formula for monthly-salaried employees:
      - Actual Calendar Days = calendar.monthrange(year, month)[1]  (28/29/30/31)
      - Daily Calculation Rate = Monthly Salary / Actual Calendar Days (unrounded in math)
      - Payable Days = Present*1 + Half-day*0.5 (+ confirmed paid leave/holiday/weekly off)
      - Earned Salary = ROUND_HALF_UP(sum(Daily Rate * Day Weight), 0.01)
      - Final Payable = max(0, Earned Salary - Other Deductions - Outstanding Advances)

    Never modifies approved, finalized, partially_paid, paid, or reversed snapshots.
    Never treats missing/unmarked dates as absent and never earns salary on future dates.
    """
    cal_days = calendar.monthrange(period.year, period.month)[1]
    start_date = date(period.year, period.month, 1)
    end_date = date(period.year, period.month, cal_days)
    today = timezone.now().date()
    missing_check_until = min(end_date, today)

    org_settings = OrganizationSettings.objects.filter(
        organization_id=period.organization_id
    ).first()
    rounding_mode = (
        org_settings.salary_rounding_mode
        if org_settings
        else OrganizationSettings.SalaryRoundingMode.TWO_DECIMAL
    )
    policy_confirmed = org_settings.payroll_policy_confirmed if org_settings else False
    weekly_off_paid = bool(policy_confirmed and org_settings and org_settings.weekly_off_paid)
    paid_holiday_paid = bool(policy_confirmed and org_settings and org_settings.paid_holiday_paid)
    paid_leave_paid = bool(policy_confirmed and org_settings and org_settings.paid_leave_paid)

    employees_qs = _eligible_employees_for_period(period)
    if employee_ids is not None:
        employees_qs = employees_qs.filter(pk__in=employee_ids)
    employees = list(employees_qs)
    generated: list[PayrollRecord] = []

    with transaction.atomic():
        for emp in employees:
            existing = (
                PayrollRecord.objects.select_for_update()
                .filter(payroll_period=period, employee=emp)
                .first()
            )
            if existing and existing.status not in (
                PayrollStatus.DRAFT,
                PayrollStatus.UNDER_REVIEW,
            ):
                # Finalized snapshots remain strictly immutable.
                generated.append(existing)
                continue

            rate = get_effective_rate(emp, end_date)
            if rate is None:
                continue

            att_qs = list(
                Attendance.objects.filter(
                    employee=emp,
                    attendance_date__gte=start_date,
                    attendance_date__lte=end_date,
                )
            )
            counts = {
                AttendanceStatus.PRESENT: Decimal("0.00"),
                AttendanceStatus.ABSENT: Decimal("0.00"),
                AttendanceStatus.HALF_DAY: Decimal("0.00"),
                AttendanceStatus.PAID_LEAVE: Decimal("0.00"),
                AttendanceStatus.UNPAID_LEAVE: Decimal("0.00"),
                AttendanceStatus.WEEKLY_OFF: Decimal("0.00"),
                AttendanceStatus.HOLIDAY: Decimal("0.00"),
            }
            marked_dates: set[date] = set()
            ot_hours = Decimal("0.00")
            payable_units = Decimal("0.00")
            earned_base_exact = Decimal("0")
            policy_denom = Decimal(cal_days)

            for a in att_qs:
                # Never earn salary on future dates (> today)
                if a.attendance_date > today:
                    continue
                if a.status in counts:
                    counts[a.status] += Decimal("1.00")
                marked_dates.add(a.attendance_date)
                ot_hours += a.overtime_hours

                if a.status == AttendanceStatus.PRESENT:
                    day_weight = Decimal("1")
                elif a.status == AttendanceStatus.HALF_DAY:
                    day_weight = Decimal("0.5")
                elif a.status == AttendanceStatus.PAID_LEAVE and paid_leave_paid:
                    day_weight = Decimal("1")
                elif a.status == AttendanceStatus.HOLIDAY and paid_holiday_paid:
                    day_weight = Decimal("1")
                elif a.status == AttendanceStatus.WEEKLY_OFF and weekly_off_paid:
                    day_weight = Decimal("1")
                else:
                    day_weight = Decimal("0")

                payable_units += day_weight
                if rate.rate_type == SalaryType.MONTHLY and day_weight > 0:
                    # Use effective rate on the attended day; fall back to period rate
                    # if onboarding rate's effective_from was left at today's date.
                    day_rate_obj = get_effective_rate(emp, a.attendance_date) or rate
                    earned_base_exact += (day_rate_obj.rate_amount * day_weight) / policy_denom

            # Count unmarked attendance dates up to min(month_end, today)
            earliest_marked = min(marked_dates) if marked_dates else emp.joining_date
            eff_start = max(start_date, min(emp.joining_date, earliest_marked))
            eff_end = (
                min(missing_check_until, emp.exit_date)
                if emp.exit_date
                else missing_check_until
            )
            missing_days = 0
            if eff_start <= eff_end:
                cursor = eff_start
                while cursor <= eff_end:
                    if cursor not in marked_dates:
                        missing_days += 1
                    cursor += timedelta(days=1)

            allowances = existing.allowances if existing else Decimal("0.00")
            bonuses = existing.bonuses if existing else Decimal("0.00")
            other_deductions = existing.deductions_total if existing else Decimal("0.00")
            ot_pay = _round_policy_money(ot_hours * rate.overtime_hourly_rate, rounding_mode)

            if rate.rate_type == SalaryType.DAILY_WAGE:
                # Backward-compatibility strictly for historical/legacy daily-wage employees
                effective_rate_snap = rate.rate_amount
                per_day_rate = rate.rate_amount.quantize(Decimal("0.0001"))
                applicable_base = _round_policy_money(
                    payable_units * rate.rate_amount, rounding_mode
                )
                attendance_deduction = Decimal("0.00")
                earned_salary = _round_policy_money(
                    applicable_base + ot_pay + allowances + bonuses, rounding_mode
                )
                gross_total = earned_salary
                period_days_snap = cal_days
            else:
                effective_rate_snap = rate.rate_amount
                # Display snapshot only — NOT used in multiplication above!
                per_day_rate = (rate.rate_amount / policy_denom).quantize(
                    Decimal("0.0001"), rounding=ROUND_HALF_UP
                )
                applicable_base = _round_policy_money(earned_base_exact, rounding_mode)
                # Informational shortfall vs full monthly salary (NEVER subtracted again!)
                attendance_deduction = _round_policy_money(
                    max(Decimal("0.00"), rate.rate_amount - applicable_base), rounding_mode
                )
                earned_salary = _round_policy_money(
                    applicable_base + ot_pay + allowances + bonuses, rounding_mode
                )
                gross_total = earned_salary
                period_days_snap = cal_days

            # Respect manually allocated recoveries if already attached to this draft
            manual_adv_total = (
                round_money(
                    Decimal(
                        existing.advance_recoveries.aggregate(s=Sum("amount"))["s"] or "0.00"
                    )
                )
                if existing
                else Decimal("0.00")
            )
            outstanding_adv_list = _outstanding_advances_for_employee(emp)
            total_outstanding_adv = round_money(
                sum((a.remaining_amount for a in outstanding_adv_list), Decimal("0.00"))
            )

            available_after_other_ded = max(Decimal("0.00"), earned_salary - other_deductions)
            if manual_adv_total > 0:
                planned_adv_recovery = manual_adv_total
                unrecovered_balance = total_outstanding_adv
            else:
                planned_adv_recovery = _round_policy_money(
                    min(total_outstanding_adv, available_after_other_ded), rounding_mode
                )
                unrecovered_balance = round_money(
                    max(Decimal("0.00"), total_outstanding_adv - planned_adv_recovery)
                )

            net_payable = _round_policy_money(
                max(Decimal("0.00"), available_after_other_ded - planned_adv_recovery),
                rounding_mode,
            )
            slip_no = (
                existing.slip_no
                if (existing and existing.slip_no)
                else f"SLIP-{period.year}{period.month:02d}-{emp.employee_code}"
            )

            fields = {
                "salary_type_snapshot": rate.rate_type,
                "rate_snapshot": effective_rate_snap,
                "overtime_rate_snapshot": rate.overtime_hourly_rate,
                "payable_units_snapshot": payable_units.quantize(Decimal("0.01")),
                "policy_days_snapshot": period_days_snap,
                "per_day_rate_snapshot": per_day_rate,
                "present_days_snapshot": counts[AttendanceStatus.PRESENT],
                "absent_days_snapshot": counts[AttendanceStatus.ABSENT],
                "half_days_snapshot": counts[AttendanceStatus.HALF_DAY],
                "paid_leave_days_snapshot": counts[AttendanceStatus.PAID_LEAVE],
                "unpaid_leave_days_snapshot": counts[AttendanceStatus.UNPAID_LEAVE],
                "weekly_off_days_snapshot": counts[AttendanceStatus.WEEKLY_OFF],
                "holiday_days_snapshot": counts[AttendanceStatus.HOLIDAY],
                "missing_attendance_days": missing_days,
                "overtime_hours_snapshot": ot_hours,
                "prorated_base_salary": applicable_base,
                "attendance_deduction": attendance_deduction,
                "earned_salary": earned_salary,
                "base_earnings": applicable_base,
                "overtime_pay": ot_pay,
                "gross_earnings": gross_total,
                "advance_recovery_total": planned_adv_recovery,
                "unrecovered_advance_balance": unrecovered_balance,
                "slip_no": slip_no,
                "net_payable": net_payable,
                "updated_by": actor,
            }
            if existing:
                for k, v in fields.items():
                    setattr(existing, k, v)
                existing.save()
                generated.append(existing)
            else:
                generated.append(
                    PayrollRecord.objects.create(
                        organization=period.organization,
                        plant=period.plant,
                        payroll_period=period,
                        employee=emp,
                        status=PayrollStatus.DRAFT,
                        created_by=actor,
                        **fields,
                    )
                )

        if employee_ids is None:
            log_audit_event(
                action="payroll.period_generated",
                entity_type="payroll_period",
                entity_id=str(period.pk),
                actor=actor,
                organization=period.organization,
                plant=period.plant,
                new_values={"year": period.year, "month": period.month, "records": len(generated)},
                request=request,
            )
    return generated


def refresh_employee_draft_payroll(
    *,
    employee: Employee,
    year: int | None = None,
    month: int | None = None,
    actor: Any,
) -> None:
    """Automatically refresh DRAFT/UNDER_REVIEW payroll records without touching finalized ones."""
    qs = PayrollPeriod.objects.filter(
        organization_id=employee.organization_id,
        plant_id=employee.plant_id,
    )
    if year is not None and month is not None:
        qs = qs.filter(year=year, month=month)
    for period in qs:
        rec = PayrollRecord.objects.filter(payroll_period=period, employee=employee).first()
        if rec and rec.status not in (PayrollStatus.DRAFT, PayrollStatus.UNDER_REVIEW):
            continue
        generate_payroll_period(period=period, actor=actor, employee_ids={employee.pk})


def record_employee_advance(
    *,
    employee: Employee,
    advance_date: date,
    amount: Decimal,
    payment_method: str,
    reference_no: str = "",
    reason: str = "",
    idempotency_key: str = "",
    actor: Any,
    request: Any | None = None,
) -> EmployeeAdvance:
    """Atomically record a salary advance and post Dr 1200 Employee Advances / Cr Cash-Bank.

    Advances are tracked as an asset (NOT salary expense) so month-end payroll
    recovery settles 1200 without double-counting expenses or cash outflows.
    """
    adv_amt = round_money(Decimal(amount))
    if adv_amt <= 0:
        raise ValidationError("Advance amount must be greater than zero.")

    with transaction.atomic():
        advance = EmployeeAdvance.objects.create(
            organization=employee.organization,
            plant=employee.plant,
            advance_no=f"ADV-{advance_date.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}",
            employee=employee,
            advance_date=advance_date,
            amount=adv_amt,
            payment_method=payment_method,
            reference_no=reference_no.strip(),
            reason=reason.strip(),
            idempotency_key=idempotency_key.strip(),
            status=AdvanceStatus.APPROVED,
            approved_by=actor if actor and getattr(actor, "is_authenticated", False) else None,
            approved_at=timezone.now(),
            created_by=actor if actor and getattr(actor, "is_authenticated", False) else None,
            updated_by=actor if actor and getattr(actor, "is_authenticated", False) else None,
        )

        accts = seed_default_accounts(employee.organization)
        post_journal_entry(
            organization=employee.organization,
            plant=employee.plant,
            entry_date=advance_date,
            description=(
                f"Salary advance {advance.advance_no} to {employee.employee_code} "
                f"({payment_method})"
            ),
            lines=[
                {
                    "account": accts["1200"],  # Employee Advances (Asset)
                    "debit": adv_amt,
                    "credit": Decimal("0.00"),
                    "description": reason.strip() or f"Advance {employee.employee_code}",
                },
                {
                    "account": accts[_cash_or_bank_code(payment_method)],
                    "debit": Decimal("0.00"),
                    "credit": adv_amt,
                    "description": f"Paid via {payment_method}",
                },
            ],
            actor=actor,
            source_type="employee_advance",
            source_id=str(advance.pk),
            posting_event="advance_paid",
            request=request,
        )

        log_audit_event(
            action="payroll.advance_recorded",
            entity_type="employee_advance",
            entity_id=str(advance.pk),
            actor=actor,
            organization=employee.organization,
            plant=employee.plant,
            new_values={
                "advance_no": advance.advance_no,
                "employee_code": employee.employee_code,
                "amount": str(adv_amt),
                "payment_method": payment_method,
            },
            request=request,
        )

        # Auto-update provisional draft payroll so advance recovery stays live
        refresh_employee_draft_payroll(employee=employee, actor=actor)
    return advance


def apply_advance_recovery(
    *,
    record: PayrollRecord,
    advance: EmployeeAdvance,
    amount: Decimal,
    actor: Any,
) -> AdvanceRecovery:
    """Manually allocate advance recovery once without double-counting."""
    rec_amt = round_money(Decimal(amount))
    if rec_amt <= 0:
        raise ValidationError("Recovery amount must be positive.")

    with transaction.atomic():
        locked_rec = PayrollRecord.objects.select_for_update().get(pk=record.pk)
        locked_adv = EmployeeAdvance.objects.select_for_update().get(pk=advance.pk)

        if locked_rec.status not in (PayrollStatus.DRAFT, PayrollStatus.UNDER_REVIEW):
            raise ValidationError("Cannot adjust advance recovery on finalized payroll.")
        if locked_adv.employee_id != locked_rec.employee_id:
            raise ValidationError("Advance does not belong to this employee.")
        if rec_amt > locked_adv.remaining_amount:
            raise ValidationError("Recovery amount exceeds remaining advance balance.")
        available = max(Decimal("0.00"), locked_rec.gross_earnings - locked_rec.deductions_total)
        if AdvanceRecovery.objects.filter(payroll_record=locked_rec, advance=locked_adv).exists():
            raise ValidationError("This advance is already allocated to this payroll record.")

        already_linked = round_money(
            Decimal(locked_rec.advance_recoveries.aggregate(s=Sum("amount"))["s"] or "0.00")
        )
        if already_linked + rec_amt > available:
            raise ValidationError("Recovery amount exceeds payroll net payable.")

        recovery = AdvanceRecovery.objects.create(
            payroll_record=locked_rec, advance=locked_adv, amount=rec_amt
        )
        locked_adv.recovered_amount = round_money(locked_adv.recovered_amount + rec_amt)
        locked_adv.status = (
            AdvanceStatus.RECOVERED
            if locked_adv.recovered_amount >= locked_adv.amount
            else AdvanceStatus.PARTIALLY_RECOVERED
        )
        locked_adv.updated_by = actor
        locked_adv.save(update_fields=["recovered_amount", "status", "updated_by", "updated_at"])

        locked_rec.advance_recovery_total = round_money(already_linked + rec_amt)
        locked_rec.net_payable = round_money(
            max(Decimal("0.00"), available - locked_rec.advance_recovery_total)
        )
        locked_rec.updated_by = actor
        locked_rec.save(
            update_fields=["advance_recovery_total", "net_payable", "updated_by", "updated_at"]
        )
    return recovery


def _commit_fifo_advance_recoveries(*, locked_rec: PayrollRecord, actor: Any) -> Decimal:
    """Commit AdvanceRecovery ledger rows FIFO on finalization if not already linked."""
    already_linked = round_money(
        Decimal(locked_rec.advance_recoveries.aggregate(s=Sum("amount"))["s"] or "0.00")
    )
    if already_linked > 0:
        return already_linked

    target = round_money(locked_rec.advance_recovery_total)
    if target <= 0:
        return Decimal("0.00")

    remaining_to_allocate = target
    allocated_total = Decimal("0.00")
    advances = list(
        EmployeeAdvance.objects.select_for_update()
        .filter(
            employee_id=locked_rec.employee_id,
            status__in=[AdvanceStatus.APPROVED, AdvanceStatus.PARTIALLY_RECOVERED],
        )
        .order_by("advance_date", "created_at")
    )
    for adv in advances:
        if remaining_to_allocate <= 0:
            break
        take = min(adv.remaining_amount, remaining_to_allocate)
        if take <= 0:
            continue
        AdvanceRecovery.objects.create(
            payroll_record=locked_rec,
            advance=adv,
            amount=take,
        )
        adv.recovered_amount = round_money(adv.recovered_amount + take)
        adv.status = (
            AdvanceStatus.RECOVERED
            if adv.recovered_amount >= adv.amount
            else AdvanceStatus.PARTIALLY_RECOVERED
        )
        adv.updated_by = actor
        adv.save(update_fields=["recovered_amount", "status", "updated_by", "updated_at"])
        allocated_total = round_money(allocated_total + take)
        remaining_to_allocate = round_money(remaining_to_allocate - take)
    return allocated_total


def approve_payroll_record(
    *,
    record: PayrollRecord,
    actor: Any,
    finalized_status: str = PayrollStatus.APPROVED,
    acknowledge_missing_attendance: bool = False,
    request: Any | None = None,
) -> PayrollRecord:
    """Finalize payroll snapshot, commit advance recoveries, lock attendance & post accrual."""
    with transaction.atomic():
        locked = (
            PayrollRecord.objects.select_for_update()
            .select_related("payroll_period", "employee", "organization", "plant")
            .get(pk=record.pk)
        )
        if locked.status not in (PayrollStatus.DRAFT, PayrollStatus.UNDER_REVIEW):
            raise ValidationError("Only draft or under-review payroll records can be finalized.")

        if locked.missing_attendance_days > 0 and not acknowledge_missing_attendance:
            raise ValidationError(
                f"{locked.missing_attendance_days} attendance date(s) are missing for "
                f"{locked.employee.employee_code}. Review missing attendance or explicitly "
                "acknowledge before finalizing."
            )

        committed_recovery = _commit_fifo_advance_recoveries(locked_rec=locked, actor=actor)
        available = max(Decimal("0.00"), locked.gross_earnings - locked.deductions_total)
        # Recompute unrecovered balance accurately against all remaining approved advances
        total_remaining_after = round_money(
            sum(
                (a.remaining_amount for a in _outstanding_advances_for_employee(locked.employee)),
                Decimal("0.00"),
            )
        )
        locked.advance_recovery_total = committed_recovery
        locked.unrecovered_advance_balance = total_remaining_after
        locked.net_payable = round_money(max(Decimal("0.00"), available - committed_recovery))
        locked.status = finalized_status
        locked.approved_by = actor
        locked.approved_at = timezone.now()
        locked.updated_by = actor
        locked.save(
            update_fields=[
                "advance_recovery_total",
                "unrecovered_advance_balance",
                "net_payable",
                "status",
                "approved_by",
                "approved_at",
                "updated_by",
                "updated_at",
            ]
        )

        # Lock attendance period so historical payroll inputs remain immutable
        lock_attendance_period(
            plant=locked.plant,
            year=locked.payroll_period.year,
            month=locked.payroll_period.month,
            actor=actor,
        )

        if locked.gross_earnings > 0:
            accts = seed_default_accounts(locked.organization)
            expense_amt = locked.gross_earnings - locked.deductions_total
            lines: list[dict[str, Any]] = [
                {
                    "account": accts["5000"],  # Salaries & Wages Expense
                    "debit": expense_amt,
                    "credit": Decimal("0.00"),
                    "description": f"Payroll accrual {locked.employee.employee_code}",
                }
            ]
            if locked.net_payable > 0:
                lines.append(
                    {
                        "account": accts["2100"],  # Salaries Payable
                        "debit": Decimal("0.00"),
                        "credit": locked.net_payable,
                        "description": f"Payable {locked.employee.employee_code}",
                    }
                )
            if locked.advance_recovery_total > 0:
                lines.append(
                    {
                        "account": accts["1200"],  # Employee Advances settled
                        "debit": Decimal("0.00"),
                        "credit": locked.advance_recovery_total,
                        "description": f"Advance recovery {locked.employee.employee_code}",
                    }
                )
            post_journal_entry(
                organization=locked.organization,
                plant=locked.plant,
                entry_date=timezone.now().date(),
                description=(
                    f"Payroll finalization {locked.employee.employee_code} "
                    f"({locked.payroll_period.year}-{locked.payroll_period.month:02d})"
                ),
                lines=lines,
                actor=actor,
                source_type="payroll_record",
                source_id=str(locked.pk),
                posting_event="approval_accrual",
                request=request,
            )

        log_audit_event(
            action="payroll.record_finalized",
            entity_type="payroll_record",
            entity_id=str(locked.pk),
            actor=actor,
            organization=locked.organization,
            plant=locked.plant,
            new_values={
                "employee_code": locked.employee.employee_code,
                "status": locked.status,
                "net_payable": str(locked.net_payable),
                "advance_recovery": str(locked.advance_recovery_total),
                "unrecovered_advance": str(locked.unrecovered_advance_balance),
                "rate_snapshot": str(locked.rate_snapshot),
            },
            request=request,
        )
    return locked


def reverse_payroll_record(
    *,
    record: PayrollRecord,
    reason: str,
    actor: Any,
    request: Any | None = None,
) -> PayrollRecord:
    """Safely reverse a finalized payroll record and restore linked advance recovery balances."""
    if not reason.strip():
        raise ValidationError("A reason is required to reverse a payroll record.")

    from apps.finance.models import JournalEntry

    with transaction.atomic():
        locked = (
            PayrollRecord.objects.select_for_update()
            .select_related("employee", "organization", "plant", "payroll_period")
            .get(pk=record.pk)
        )
        if locked.status not in (PayrollStatus.APPROVED, PayrollStatus.FINALIZED):
            raise ValidationError("Only unpaid finalized/approved payroll records can be reversed.")
        if locked.paid_amount > 0:
            raise ValidationError("Reverse linked salary payments before reversing this payroll.")

        # Restore every linked advance recovery atomically
        for rec_link in list(locked.advance_recoveries.select_related("advance")):
            adv = EmployeeAdvance.objects.select_for_update().get(pk=rec_link.advance_id)
            adv.recovered_amount = round_money(
                max(Decimal("0.00"), adv.recovered_amount - rec_link.amount)
            )
            adv.status = (
                AdvanceStatus.APPROVED
                if adv.recovered_amount == 0
                else AdvanceStatus.PARTIALLY_RECOVERED
            )
            adv.updated_by = actor
            adv.save(update_fields=["recovered_amount", "status", "updated_by", "updated_at"])
            rec_link.delete()

        je = JournalEntry.objects.filter(
            organization_id=locked.organization_id,
            source_type="payroll_record",
            source_id=str(locked.pk),
            posting_event="approval_accrual",
        ).first()
        if je:
            reverse_journal_entry(
                entry=je,
                reversal_date=timezone.now().date(),
                reason=reason,
                actor=actor,
                request=request,
            )

        locked.status = PayrollStatus.REVERSED
        locked.updated_by = actor
        locked.save(update_fields=["status", "updated_by", "updated_at"])

        log_audit_event(
            action="payroll.record_reversed",
            entity_type="payroll_record",
            entity_id=str(locked.pk),
            actor=actor,
            organization=locked.organization,
            plant=locked.plant,
            reason=reason,
            request=request,
        )
    return locked


def record_salary_payment(
    *,
    payroll_record: PayrollRecord,
    amount: Decimal,
    payment_date: date,
    payment_method: str,
    reference_no: str,
    idempotency_key: str,
    actor: Any,
    batch: PaymentBatch | None = None,
    notes: str = "",
    request: Any | None = None,
) -> SalaryPayment:
    """Atomically record a partial or full salary payment with row lock & journal posting."""
    pay_amount = round_money(Decimal(amount))
    if pay_amount <= 0:
        raise ValidationError("Payment amount must be greater than zero.")

    with transaction.atomic():
        locked_rec = (
            PayrollRecord.objects.select_for_update()
            .select_related("employee", "organization", "plant", "payroll_period")
            .get(pk=payroll_record.pk)
        )
        if locked_rec.status not in (
            PayrollStatus.APPROVED,
            PayrollStatus.FINALIZED,
            PayrollStatus.PARTIALLY_PAID,
        ):
            raise ValidationError(
                "Payments can only be recorded against finalized/approved payroll records."
            )
        if pay_amount > locked_rec.pending_amount:
            raise ValidationError(
                f"Payment (₹{pay_amount}) exceeds pending balance (₹{locked_rec.pending_amount})."
            )

        payment = SalaryPayment.objects.create(
            organization=locked_rec.organization,
            plant=locked_rec.plant,
            batch=batch,
            employee=locked_rec.employee,
            payment_date=payment_date,
            amount=pay_amount,
            payment_method=payment_method,
            reference_no=reference_no.strip(),
            reason=notes.strip(),
            status=PaymentStatus.CONFIRMED,
            idempotency_key=idempotency_key,
            created_by=actor,
            updated_by=actor,
        )
        PaymentAllocation.objects.create(
            salary_payment=payment, payroll_record=locked_rec, amount=pay_amount
        )

        locked_rec.paid_amount = round_money(locked_rec.paid_amount + pay_amount)
        locked_rec.status = (
            PayrollStatus.PAID
            if locked_rec.paid_amount >= locked_rec.net_payable
            else PayrollStatus.PARTIALLY_PAID
        )
        locked_rec.updated_by = actor
        locked_rec.save(update_fields=["paid_amount", "status", "updated_by", "updated_at"])

        accts = seed_default_accounts(locked_rec.organization)
        post_journal_entry(
            organization=locked_rec.organization,
            plant=locked_rec.plant,
            entry_date=payment_date,
            description=(
                f"Salary payment {locked_rec.employee.employee_code} ({payment_method})"
            ),
            lines=[
                {
                    "account": accts["2100"],  # Salaries Payable
                    "debit": pay_amount,
                    "credit": Decimal("0.00"),
                    "description": f"Ref {reference_no}" if reference_no else "Salary payout",
                },
                {
                    "account": accts[_cash_or_bank_code(payment_method)],
                    "debit": Decimal("0.00"),
                    "credit": pay_amount,
                    "description": f"Paid via {payment_method}",
                },
            ],
            actor=actor,
            source_type="salary_payment",
            source_id=str(payment.pk),
            posting_event="payment",
            request=request,
        )

        log_audit_event(
            action="payroll.payment_recorded",
            entity_type="salary_payment",
            entity_id=str(payment.pk),
            actor=actor,
            organization=locked_rec.organization,
            plant=locked_rec.plant,
            new_values={
                "employee_code": locked_rec.employee.employee_code,
                "amount": str(pay_amount),
                "pending_after": str(locked_rec.pending_amount),
                "method": payment_method,
            },
            request=request,
        )
    return payment


def record_bulk_payment_batch(
    *,
    period: PayrollPeriod,
    items: list[dict[str, Any]],
    payment_date: date,
    payment_method: str,
    reference_no: str,
    idempotency_key: str,
    notes: str,
    actor: Any,
    request: Any | None = None,
) -> PaymentBatch:
    """Record a multi-employee salary payment batch atomically with deterministic locking."""
    if not items:
        raise ValidationError("At least one employee payment item is required.")

    total = round_money(sum((Decimal(i["amount"]) for i in items), Decimal("0.00")))
    if total <= 0:
        raise ValidationError("Batch total must be greater than zero.")

    sorted_items = sorted(items, key=lambda x: str(x["payroll_record_id"]))

    with transaction.atomic():
        batch = PaymentBatch.objects.create(
            organization=period.organization,
            plant=period.plant,
            payroll_period=period,
            batch_no=f"PAY-{payment_date.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}",
            payment_date=payment_date,
            payment_method=payment_method,
            reference_no=reference_no.strip(),
            total_amount=total,
            status=PaymentStatus.CONFIRMED,
            idempotency_key=idempotency_key,
            notes=notes.strip(),
            created_by=actor,
            updated_by=actor,
        )
        for idx, item in enumerate(sorted_items):
            rec = PayrollRecord.objects.get(
                pk=item["payroll_record_id"],
                organization_id=period.organization_id,
                payroll_period=period,
            )
            record_salary_payment(
                payroll_record=rec,
                amount=Decimal(item["amount"]),
                payment_date=payment_date,
                payment_method=payment_method,
                reference_no=reference_no,
                idempotency_key=f"{idempotency_key}:item:{idx}",
                actor=actor,
                batch=batch,
                request=request,
            )
    return batch


def reverse_salary_payment(
    *,
    payment: SalaryPayment,
    reason: str,
    actor: Any,
    request: Any | None = None,
) -> SalaryPayment:
    """Compensating reversal of an erroneous salary payment."""
    if not reason.strip():
        raise ValidationError("A reason is required to reverse a salary payment.")

    from apps.finance.models import JournalEntry

    with transaction.atomic():
        locked_pay = SalaryPayment.objects.select_for_update().get(pk=payment.pk)
        if locked_pay.status == PaymentStatus.REVERSED:
            raise ValidationError("This payment has already been reversed.")

        alloc = locked_pay.allocations.select_related("payroll_record").first()
        if alloc:
            rec = PayrollRecord.objects.select_for_update().get(pk=alloc.payroll_record_id)
            rec.paid_amount = round_money(max(Decimal("0.00"), rec.paid_amount - alloc.amount))
            rec.status = (
                PayrollStatus.APPROVED
                if rec.paid_amount == 0
                else PayrollStatus.PARTIALLY_PAID
            )
            rec.updated_by = actor
            rec.save(update_fields=["paid_amount", "status", "updated_by", "updated_at"])

        je = JournalEntry.objects.filter(
            organization_id=locked_pay.organization_id,
            source_type="salary_payment",
            source_id=str(locked_pay.pk),
            posting_event="payment",
        ).first()
        if je:
            reverse_journal_entry(
                entry=je,
                reversal_date=timezone.now().date(),
                reason=reason,
                actor=actor,
                request=request,
            )

        locked_pay.status = PaymentStatus.REVERSED
        locked_pay.reason = reason.strip()
        locked_pay.updated_by = actor
        locked_pay.save(update_fields=["status", "reason", "updated_by", "updated_at"])

        log_audit_event(
            action="payroll.payment_reversed",
            entity_type="salary_payment",
            entity_id=str(locked_pay.pk),
            actor=actor,
            organization=locked_pay.organization,
            plant=locked_pay.plant,
            reason=reason,
            request=request,
        )
    return locked_pay


def queue_monthly_payroll_drive_bundle(
    *,
    period: PayrollPeriod,
    actor: Any,
) -> list[ReportUploadQueue]:
    """Queue monthly payroll reports for Google Drive upload (offline-safe retry queue).

    NOTE: Does NOT claim live Google Drive upload succeeded without OAuth credentials.
    Employee salary slips are queued ONLY when explicitly enabled in OrganizationSettings.
    """
    org_settings = OrganizationSettings.objects.filter(
        organization_id=period.organization_id
    ).first()
    slips_enabled = org_settings.google_drive_salary_slips_enabled if org_settings else False
    month_name = calendar.month_name[period.month]
    base_folder = (
        f"StoneCrusher ERP Backup/{period.year}/{month_name}/Monthly Payroll"
    )
    ref_period = f"{period.year}-{period.month:02d}"
    xlsx_mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    items_to_queue = [
        ("monthly_payroll_xlsx", base_folder, "Monthly_Payroll.xlsx", xlsx_mime),
        ("monthly_payroll_pdf", base_folder, "Monthly_Payroll_Summary.pdf", "application/pdf"),
        ("advance_recovery_xlsx", base_folder, "Advance_Recovery_Report.xlsx", xlsx_mime),
    ]
    if slips_enabled:
        slips_folder = f"{base_folder}/Employee_Salary_Slips"
        for rec in period.records.select_related("employee").all():
            items_to_queue.append(
                (
                    "employee_salary_slip",
                    slips_folder,
                    f"{rec.employee.employee_code}_{month_name}_{period.year}.pdf",
                    "application/pdf",
                )
            )
    queued: list[ReportUploadQueue] = []
    safe_actor = actor if actor and getattr(actor, "is_authenticated", False) else None
    for category, folder, fname, mime in items_to_queue:
        row = ReportUploadQueue.objects.create(
            organization=period.organization,
            plant=period.plant,
            category=category,
            folder_path=folder,
            file_name=fname,
            mime_type=mime,
            status=ReportUploadQueue.UploadStatus.QUEUED,
            last_error="Google Drive OAuth credentials not configured; queued locally for retry.",
            reference_period=ref_period,
            created_by=safe_actor,
            updated_by=safe_actor,
        )
        queued.append(row)
    return queued
