"""Mandatory Acceptance Tests: Strict Attendance-Based Monthly Payroll & Advances."""
import calendar
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.accounts.models import Role, RoleCode, User, UserPlantRole
from apps.attendance.models import Attendance, AttendanceStatus
from apps.attendance.services import mark_single_attendance
from apps.employees.models import Employee, SalaryType
from apps.employees.services import add_salary_rate, seed_default_designations
from apps.finance.cashflow import compute_cash_flow_summary
from apps.finance.models import JournalLine
from apps.organizations.models import Organization, OrganizationSettings, Plant
from apps.payroll.models import (
    AdvanceStatus,
    EmployeeAdvance,
    PaymentMethod,
    PayrollPeriod,
    PayrollStatus,
    ReportUploadQueue,
)
from apps.payroll.pdf import render_salary_slip_pdf
from apps.payroll.services import (
    approve_payroll_record,
    generate_payroll_period,
    get_missing_attendance_report,
    queue_monthly_payroll_drive_bundle,
    record_employee_advance,
    record_salary_payment,
    reverse_payroll_record,
)


@pytest.fixture
def monthly_env(db):
    call_command("seed_rbac")
    roles = {r.code: r for r in Role.objects.all()}

    org = Organization.objects.create(name="Sahyadri Monthly", slug="sahyadri-monthly")
    settings_obj = OrganizationSettings.objects.create(
        organization=org,
        payable_day_policy=OrganizationSettings.PayableDayPolicy.CALENDAR_DAYS,
        payroll_policy_confirmed=True,
        weekly_off_paid=True,
        paid_holiday_paid=True,
        paid_leave_paid=True,
    )
    seed_default_designations(org)
    plant = Plant.objects.create(organization=org, code="MP1", name="Main Plant")

    owner = User.objects.create_user(
        email="owner@monthly.test",
        password="StrongPassword!123",
        full_name="Owner",
        organization=org,
    )
    UserPlantRole.objects.create(user=owner, plant=plant, role=roles[RoleCode.OWNER])
    return {"org": org, "settings": settings_obj, "plant": plant, "owner": owner}


def _make_monthly_emp(env, code: str, name: str, salary: str, joined=date(2024, 1, 1)):
    emp = Employee.objects.create(
        organization=env["org"],
        plant=env["plant"],
        employee_code=code,
        full_name=name,
        employment_type="permanent",
        salary_type=SalaryType.MONTHLY,
        joining_date=joined,
    )
    add_salary_rate(
        employee=emp,
        rate_type=SalaryType.MONTHLY,
        rate_amount=Decimal(salary),
        effective_from=joined,
        actor=env["owner"],
    )
    return emp


def _mark_days(env, emp, year: int, month: int, present: int = 0, half: int = 0, absent: int = 0):
    day = 1
    for _ in range(present):
        Attendance.objects.create(
            organization=env["org"], plant=env["plant"], employee=emp,
            attendance_date=date(year, month, day),
            status=AttendanceStatus.PRESENT, payable_units=Decimal("1.00"),
        )
        day += 1
    for _ in range(half):
        Attendance.objects.create(
            organization=env["org"], plant=env["plant"], employee=emp,
            attendance_date=date(year, month, day),
            status=AttendanceStatus.HALF_DAY, payable_units=Decimal("0.50"),
        )
        day += 1
    for _ in range(absent):
        Attendance.objects.create(
            organization=env["org"], plant=env["plant"], employee=emp,
            attendance_date=date(year, month, day),
            status=AttendanceStatus.ABSENT, payable_units=Decimal("0.00"),
        )
        day += 1


@pytest.mark.django_db
def test_client_examples_1_to_5_and_rounding(monthly_env):
    """Exact verification of client examples 1-5 + full 31-day December."""
    # Example 1: ₹15,000, Dec (31 days), 5 present, 0 half-day -> ₹2,419.35
    e1 = _make_monthly_emp(monthly_env, "EX-1", "Ex One", "15000.00")
    _mark_days(monthly_env, e1, 2025, 12, present=5)
    dec = PayrollPeriod.objects.create(
        organization=monthly_env["org"], plant=monthly_env["plant"], year=2025, month=12
    )
    r1 = generate_payroll_period(period=dec, actor=monthly_env["owner"], employee_ids={e1.pk})[0]
    assert r1.policy_days_snapshot == 31
    assert r1.payable_units_snapshot == Decimal("5.00")
    assert r1.earned_salary == Decimal("2419.35")
    assert r1.net_payable == Decimal("2419.35")

    # Example 2: ₹15,000, April (30 days), 25 present, ₹500 advance -> ₹12,500 earned / ₹12,000 net
    e2 = _make_monthly_emp(monthly_env, "EX-2", "Ex Two", "15000.00")
    _mark_days(monthly_env, e2, 2026, 4, present=25)
    record_employee_advance(
        employee=e2, advance_date=date(2026, 4, 10), amount=Decimal("500.00"),
        payment_method=PaymentMethod.CASH, actor=monthly_env["owner"],
    )
    apr = PayrollPeriod.objects.create(
        organization=monthly_env["org"], plant=monthly_env["plant"], year=2026, month=4
    )
    r2 = generate_payroll_period(period=apr, actor=monthly_env["owner"], employee_ids={e2.pk})[0]
    assert r2.policy_days_snapshot == 30
    assert r2.earned_salary == Decimal("12500.00")
    assert r2.advance_recovery_total == Decimal("500.00")
    assert r2.net_payable == Decimal("12000.00")

    # Example 3: ₹19,000, Dec (31 days), 4 present -> ₹2,451.61
    e3 = _make_monthly_emp(monthly_env, "EX-3", "Ex Three", "19000.00")
    _mark_days(monthly_env, e3, 2025, 12, present=4)
    r3 = generate_payroll_period(period=dec, actor=monthly_env["owner"], employee_ids={e3.pk})[0]
    assert r3.earned_salary == Decimal("2451.61")
    assert r3.net_payable == Decimal("2451.61")

    # Example 4: ₹15,000, Dec (31 days), 25 present, 2 half-days, ₹1,000 adv -> 26 days
    # Earned = ₹12,580.65, Final = ₹11,580.65
    e4 = _make_monthly_emp(monthly_env, "EX-4", "Ex Four", "15000.00")
    _mark_days(monthly_env, e4, 2025, 12, present=25, half=2)
    record_employee_advance(
        employee=e4, advance_date=date(2025, 12, 15), amount=Decimal("1000.00"),
        payment_method=PaymentMethod.UPI, actor=monthly_env["owner"],
    )
    r4 = generate_payroll_period(period=dec, actor=monthly_env["owner"], employee_ids={e4.pk})[0]
    assert r4.payable_units_snapshot == Decimal("26.00")
    assert r4.earned_salary == Decimal("12580.65")
    assert r4.advance_recovery_total == Decimal("1000.00")
    assert r4.net_payable == Decimal("11580.65")

    # Example 5: Zero attendance -> ₹0.00 earned salary
    e5 = _make_monthly_emp(monthly_env, "EX-5", "Ex Five", "15000.00")
    r5 = generate_payroll_period(period=dec, actor=monthly_env["owner"], employee_ids={e5.pk})[0]
    assert r5.payable_units_snapshot == Decimal("0.00")
    assert r5.earned_salary == Decimal("0.00")
    assert r5.net_payable == Decimal("0.00")

    # Full 31-day December at ₹15,000 -> EXACTLY ₹15,000.00 (no rounding drift!)
    e_full = _make_monthly_emp(monthly_env, "EX-FULL", "Full Dec", "15000.00")
    _mark_days(monthly_env, e_full, 2025, 12, present=31)
    rf = generate_payroll_period(
        period=dec, actor=monthly_env["owner"], employee_ids={e_full.pk}
    )[0]
    assert rf.payable_units_snapshot == Decimal("31.00")
    assert rf.earned_salary == Decimal("15000.00")
    assert rf.net_payable == Decimal("15000.00")


@pytest.mark.django_db
def test_leap_year_28_29_days_future_dates_and_auto_refresh(monthly_env):
    """Tests 28-day Feb (2026), 29-day leap Feb (2024), future exclusion & auto-refresh."""
    emp = _make_monthly_emp(monthly_env, "EMP-LEAP", "Leap Tester", "29000.00")

    # 2024 leap year: 29 calendar days -> 29 present = ₹29,000.00; 14.5 payable = ₹14,500.00
    assert calendar.monthrange(2024, 2)[1] == 29
    _mark_days(monthly_env, emp, 2024, 2, present=14, half=1)
    p24 = PayrollPeriod.objects.create(
        organization=monthly_env["org"], plant=monthly_env["plant"], year=2024, month=2
    )
    r24 = generate_payroll_period(period=p24, actor=monthly_env["owner"])[0]
    assert r24.policy_days_snapshot == 29
    assert r24.earned_salary == Decimal("14500.00")

    # 2026 non-leap Feb: 28 calendar days -> 28 present = ₹29,000.00
    assert calendar.monthrange(2026, 2)[1] == 28
    _mark_days(monthly_env, emp, 2026, 2, present=28)
    p26 = PayrollPeriod.objects.create(
        organization=monthly_env["org"], plant=monthly_env["plant"], year=2026, month=2
    )
    r26 = generate_payroll_period(period=p26, actor=monthly_env["owner"])[0]
    assert r26.policy_days_snapshot == 28
    assert r26.earned_salary == Decimal("29000.00")

    # Auto-refresh on recording attendance & advance
    e_auto = _make_monthly_emp(monthly_env, "EMP-AUTO", "Auto Tester", "31000.00")
    today = date.today()
    cur_p = PayrollPeriod.objects.create(
        organization=monthly_env["org"],
        plant=monthly_env["plant"],
        year=today.year,
        month=today.month,
    )
    generate_payroll_period(period=cur_p, actor=monthly_env["owner"], employee_ids={e_auto.pk})
    mark_single_attendance(
        employee=e_auto,
        attendance_date=today,
        status_code=AttendanceStatus.PRESENT,
        actor=monthly_env["owner"],
    )
    rec_auto = cur_p.records.get(employee=e_auto)
    days_in_cur = calendar.monthrange(today.year, today.month)[1]
    expected_1_day = (Decimal("31000.00") / Decimal(days_in_cur)).quantize(Decimal("0.01"))
    assert rec_auto.earned_salary == expected_1_day

    # Future date (inserted directly bypassing validation) contributes 0 earned units
    future_dt = date(today.year, today.month, calendar.monthrange(today.year, today.month)[1])
    if future_dt > today:
        Attendance.objects.create(
            organization=monthly_env["org"],
            plant=monthly_env["plant"],
            employee=e_auto,
            attendance_date=future_dt,
            status=AttendanceStatus.PRESENT,
            payable_units=Decimal("1.00"),
        )
        rec_after_fut = generate_payroll_period(
            period=cur_p, actor=monthly_env["owner"], employee_ids={e_auto.pk}
        )[0]
        assert rec_after_fut.earned_salary == expected_1_day

    # Recording advance automatically reduces draft net payable
    record_employee_advance(
        employee=e_auto, advance_date=today, amount=Decimal("200.00"),
        payment_method=PaymentMethod.CASH, actor=monthly_env["owner"],
    )
    rec_auto.refresh_from_db()
    assert rec_auto.advance_recovery_total == Decimal("200.00")
    assert rec_auto.net_payable == expected_1_day - Decimal("200.00")


@pytest.mark.django_db
def test_advances_policy_gating_finance_pdf_reversal_and_carry_forward(monthly_env):
    """Tests advance idempotency, unconfirmed policy gating, zero double-count & PDF slip."""
    s = monthly_env["settings"]
    s.payroll_policy_confirmed = False
    s.save(update_fields=["payroll_policy_confirmed"])

    emp = _make_monthly_emp(monthly_env, "EMP-ADV", "Advance Tester", "15000.00")
    # 1 paid leave + 1 holiday + 1 weekly off must NOT count when policy is unconfirmed
    Attendance.objects.create(
        organization=monthly_env["org"], plant=monthly_env["plant"], employee=emp,
        attendance_date=date(2025, 11, 1), status=AttendanceStatus.PAID_LEAVE,
        payable_units=Decimal("1.00"),
    )
    Attendance.objects.create(
        organization=monthly_env["org"], plant=monthly_env["plant"], employee=emp,
        attendance_date=date(2025, 11, 2), status=AttendanceStatus.HOLIDAY,
        payable_units=Decimal("1.00"),
    )
    Attendance.objects.create(
        organization=monthly_env["org"], plant=monthly_env["plant"], employee=emp,
        attendance_date=date(2025, 11, 3), status=AttendanceStatus.WEEKLY_OFF,
        payable_units=Decimal("1.00"),
    )
    nov = PayrollPeriod.objects.create(
        organization=monthly_env["org"], plant=monthly_env["plant"], year=2025, month=11
    )
    unconf = generate_payroll_period(period=nov, actor=monthly_env["owner"])[0]
    assert unconf.payable_units_snapshot == Decimal("0.00")
    assert unconf.earned_salary == Decimal("0.00")

    # Fill 27 present days & confirm policy -> now 30 payable days = ₹15,000.00
    for d in range(4, 31):
        Attendance.objects.create(
            organization=monthly_env["org"], plant=monthly_env["plant"], employee=emp,
            attendance_date=date(2025, 11, d), status=AttendanceStatus.PRESENT,
            payable_units=Decimal("1.00"),
        )
    s.payroll_policy_confirmed = True
    s.save(update_fields=["payroll_policy_confirmed"])

    client = APIClient()
    client.force_authenticate(user=monthly_env["owner"])
    for idx, amt in enumerate(["100.00", "200.00", "500.00"]):
        res = client.post(
            "/api/v1/payroll/advances/",
            {
                "employee": str(emp.pk),
                "advance_date": "2025-11-10",
                "amount": amt,
                "payment_method": "cash",
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=f"adv-strict-{idx}",
        )
        assert res.status_code == 201
    replay = client.post(
        "/api/v1/payroll/advances/",
        {
            "employee": str(emp.pk),
            "advance_date": "2025-11-10",
            "amount": "500.00",
            "payment_method": "cash",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="adv-strict-2",
    )
    assert replay.status_code == 201
    assert EmployeeAdvance.objects.filter(employee=emp).count() == 3

    nov_rec = generate_payroll_period(period=nov, actor=monthly_env["owner"])[0]
    assert nov_rec.earned_salary == Decimal("15000.00")
    assert nov_rec.advance_recovery_total == Decimal("800.00")
    assert nov_rec.net_payable == Decimal("14200.00")

    approve_payroll_record(
        record=nov_rec, actor=monthly_env["owner"], finalized_status=PayrollStatus.FINALIZED
    )
    record_salary_payment(
        payroll_record=nov_rec, amount=Decimal("14200.00"), payment_date=date(2025, 12, 1),
        payment_method=PaymentMethod.BANK_TRANSFER, reference_no="UTR-1",
        idempotency_key="strict-pay-1", actor=monthly_env["owner"],
    )

    # Zero double-counting in finance
    cf = compute_cash_flow_summary(
        organization_id=monthly_env["org"].pk, plant_ids={monthly_env["plant"].pk}
    )
    assert cf["expenses_accrued"] == "15000.00"
    assert cf["cash_outflows"] == "15000.00"
    adv_net = sum(
        (line.debit - line.credit for line in JournalLine.objects.filter(account__code="1200")),
        Decimal("0.00"),
    )
    assert adv_net == Decimal("0.00")

    # Salary slip PDF & ZIP & Drive opt-in queue
    pdf_bytes = render_salary_slip_pdf(nov_rec)
    assert pdf_bytes.startswith(b"%PDF")
    q_default = queue_monthly_payroll_drive_bundle(period=nov, actor=monthly_env["owner"])
    assert all(q.category != "employee_salary_slip" for q in q_default)
    assert all(q.status == ReportUploadQueue.UploadStatus.QUEUED for q in q_default)

    # Unpaid reversal restores advance balance
    dec = PayrollPeriod.objects.create(
        organization=monthly_env["org"], plant=monthly_env["plant"], year=2025, month=12
    )
    _mark_days(monthly_env, emp, 2025, 12, present=5)
    record_employee_advance(
        employee=emp, advance_date=date(2025, 12, 10), amount=Decimal("5000.00"),
        payment_method=PaymentMethod.CASH, actor=monthly_env["owner"],
    )
    dec_rec = generate_payroll_period(period=dec, actor=monthly_env["owner"])[0]
    assert dec_rec.net_payable == Decimal("0.00")  # Never negative!
    assert dec_rec.unrecovered_advance_balance > Decimal("0.00")
    approve_payroll_record(
        record=dec_rec, actor=monthly_env["owner"],
        finalized_status=PayrollStatus.FINALIZED, acknowledge_missing_attendance=True,
    )
    reverse_payroll_record(record=dec_rec, reason="Test restore", actor=monthly_env["owner"])
    assert EmployeeAdvance.objects.filter(
        employee=emp, amount=Decimal("5000.00"), status=AdvanceStatus.APPROVED
    ).exists()

    # Missing attendance flagged & blocks silent finalization
    today = date.today()
    if today.day > 1:
        emp_m = _make_monthly_emp(monthly_env, "EMP-MISS", "Missing", "15000.00")
        Attendance.objects.create(
            organization=monthly_env["org"], plant=monthly_env["plant"], employee=emp_m,
            attendance_date=today.replace(day=1), status=AttendanceStatus.PRESENT,
            payable_units=Decimal("1.00"),
        )
        cur = PayrollPeriod.objects.create(
            organization=monthly_env["org"], plant=monthly_env["plant"],
            year=today.year, month=today.month,
        )
        report = get_missing_attendance_report(cur)
        assert report["employees_with_missing"] >= 1
        mr = generate_payroll_period(
            period=cur, actor=monthly_env["owner"], employee_ids={emp_m.pk}
        )[0]
        assert mr.absent_days_snapshot == Decimal("0.00")
        with pytest.raises(ValidationError):
            approve_payroll_record(
                record=mr, actor=monthly_env["owner"],
                finalized_status=PayrollStatus.FINALIZED, acknowledge_missing_attendance=False,
            )

    # Daily-wage creation blocked for new employees
    bad = client.post(
        "/api/v1/employees/",
        {"full_name": "Nope", "salary_type": "daily_wage", "joining_date": "2026-01-01",
         "plant": str(monthly_env["plant"].pk)},
        format="json",
    )
    assert bad.status_code == 400
    assert (date(2026, 1, 1) - timedelta(days=1)).year == 2025
