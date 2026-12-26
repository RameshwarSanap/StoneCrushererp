"""Phase 4 tests: Finance ledger, Payroll & Bulk Payments (AC-01,02,03,07,09,11,12)."""
from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.accounts.models import Role, RoleCode, User, UserPlantRole
from apps.attendance.models import Attendance, AttendanceStatus
from apps.employees.models import Employee, SalaryType
from apps.employees.services import add_salary_rate
from apps.finance.models import JournalEntry, JournalStatus
from apps.finance.services import post_journal_entry, reverse_journal_entry, seed_default_accounts
from apps.organizations.models import Organization, OrganizationSettings, Plant
from apps.payroll.models import (
    EmployeeAdvance,
    PaymentBatch,
    PaymentMethod,
    PayrollPeriod,
    PayrollRecord,
    PayrollStatus,
    SalaryPayment,
)
from apps.payroll.services import (
    apply_advance_recovery,
    approve_payroll_record,
    generate_payroll_period,
    record_salary_payment,
)


@pytest.fixture
def p4_env(db):
    call_command("seed_rbac")
    roles = {r.code: r for r in Role.objects.all()}

    org = Organization.objects.create(name="Deccan Crushers", slug="deccan-crushers")
    OrganizationSettings.objects.create(organization=org)
    plant = Plant.objects.create(organization=org, code="P1", name="Main Plant")

    owner = User.objects.create_user(
        email="owner@deccan.test",
        password="StrongPassword!123",
        full_name="Owner",
        organization=org,
    )
    UserPlantRole.objects.create(user=owner, plant=plant, role=roles[RoleCode.OWNER])

    accountant = User.objects.create_user(
        email="acc@deccan.test",
        password="StrongPassword!123",
        full_name="Accountant",
        organization=org,
    )
    UserPlantRole.objects.create(user=accountant, plant=plant, role=roles[RoleCode.ACCOUNTANT])

    supervisor = User.objects.create_user(
        email="sup@deccan.test",
        password="StrongPassword!123",
        full_name="Supervisor",
        organization=org,
    )
    UserPlantRole.objects.create(user=supervisor, plant=plant, role=roles[RoleCode.SUPERVISOR])

    emp = Employee.objects.create(
        organization=org,
        plant=plant,
        employee_code="EMP-101",
        full_name="Vijay Shinde",
        employment_type="daily_wage",
        salary_type=SalaryType.DAILY_WAGE,
        joining_date=date(2026, 1, 1),
    )
    add_salary_rate(
        employee=emp,
        rate_type=SalaryType.DAILY_WAGE,
        rate_amount=Decimal("500.00"),
        effective_from=date(2026, 1, 1),
        actor=owner,
    )
    # 20 payable days in June 2026 (AC-01)
    for day in range(1, 21):
        Attendance.objects.create(
            organization=org,
            plant=plant,
            employee=emp,
            attendance_date=date(2026, 6, day),
            status=AttendanceStatus.PRESENT,
            payable_units=Decimal("1.00"),
        )
    period = PayrollPeriod.objects.create(
        organization=org, plant=plant, year=2026, month=6
    )
    return {
        "org": org,
        "plant": plant,
        "owner": owner,
        "accountant": accountant,
        "supervisor": supervisor,
        "emp": emp,
        "period": period,
    }


@pytest.mark.django_db
def test_ac01_daily_wage_calculation_and_ac09_snapshot_immutability(p4_env):
    """AC-01: 20 payable days * ₹500/day = ₹10,000.00 gross.
    AC-09: Salary rate change after approval must NOT alter finalized payroll.
    """
    records = generate_payroll_period(period=p4_env["period"], actor=p4_env["accountant"])
    assert len(records) == 1
    rec = records[0]
    assert rec.payable_units_snapshot == Decimal("20.00")
    assert rec.rate_snapshot == Decimal("500.00")
    assert rec.gross_earnings == Decimal("10000.00")
    assert rec.net_payable == Decimal("10000.00")

    approve_payroll_record(
        record=rec, actor=p4_env["owner"], acknowledge_missing_attendance=True
    )
    rec.refresh_from_db()
    assert rec.status == PayrollStatus.APPROVED

    # Attendance for June 2026 is now locked
    assert Attendance.objects.filter(employee=p4_env["emp"], is_locked=True).count() == 20

    # Raise daily wage to ₹750 after payroll finalization
    add_salary_rate(
        employee=p4_env["emp"],
        rate_type=SalaryType.DAILY_WAGE,
        rate_amount=Decimal("750.00"),
        effective_from=date(2026, 7, 1),
        actor=p4_env["owner"],
    )
    # Regenerating period must leave finalized snapshot unchanged
    generate_payroll_period(period=p4_env["period"], actor=p4_env["owner"])
    rec.refresh_from_db()
    assert rec.rate_snapshot == Decimal("500.00")
    assert rec.gross_earnings == Decimal("10000.00")


@pytest.mark.django_db
def test_ac02_partial_payment_and_ac03_ac12_idempotency(p4_env):
    """AC-02: ₹15,000 net payable - ₹10,000 payment = ₹5,000 pending.
    AC-03 / AC-12: Repeated payment with same Idempotency-Key creates only one payment.
    """
    rec = PayrollRecord.objects.create(
        organization=p4_env["org"],
        plant=p4_env["plant"],
        payroll_period=p4_env["period"],
        employee=p4_env["emp"],
        salary_type_snapshot=SalaryType.MONTHLY,
        rate_snapshot=Decimal("15000.00"),
        payable_units_snapshot=Decimal("30.00"),
        gross_earnings=Decimal("15000.00"),
        net_payable=Decimal("15000.00"),
        status=PayrollStatus.APPROVED,
    )

    client = APIClient()
    client.force_authenticate(user=p4_env["accountant"])
    payload = {
        "payroll_record_id": str(rec.pk),
        "amount": "10000.00",
        "payment_date": "2026-07-05",
        "payment_method": PaymentMethod.BANK_TRANSFER,
        "reference_no": "UTR-001",
    }

    first = client.post(
        "/api/v1/payroll/payments/",
        payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="idem-pay-001",
    )
    assert first.status_code == 201
    assert first["X-Idempotent-Replay"] == "false"

    # Network retry / double-click with identical key + payload
    second = client.post(
        "/api/v1/payroll/payments/",
        payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="idem-pay-001",
    )
    assert second.status_code == 201
    assert second["X-Idempotent-Replay"] == "true"
    assert second.data["id"] == first.data["id"]
    assert SalaryPayment.objects.count() == 1

    # Same key with DIFFERENT payload must return 409 Conflict
    mismatch = client.post(
        "/api/v1/payroll/payments/",
        {**payload, "amount": "5000.00"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="idem-pay-001",
    )
    assert mismatch.status_code == 409

    rec.refresh_from_db()
    assert rec.paid_amount == Decimal("10000.00")
    assert rec.pending_amount == Decimal("5000.00")
    assert rec.status == PayrollStatus.PARTIALLY_PAID

    # Salary slip PDF returns valid PDF bytes
    slip = client.get(f"/api/v1/payroll/records/{rec.pk}/slip.pdf/")
    assert slip.status_code == 200
    assert slip["Content-Type"] == "application/pdf"
    assert slip.content.startswith(b"%PDF")


@pytest.mark.django_db
def test_ac07_supervisor_cannot_approve_payroll_or_payments(p4_env):
    rec = generate_payroll_period(period=p4_env["period"], actor=p4_env["accountant"])[0]
    sup_client = APIClient()
    sup_client.force_authenticate(user=p4_env["supervisor"])

    assert sup_client.post(f"/api/v1/payroll/records/{rec.pk}/approve/").status_code == 403
    assert (
        sup_client.post(
            "/api/v1/payroll/payments/",
            {
                "payroll_record_id": str(rec.pk),
                "amount": "1000.00",
                "payment_date": "2026-07-05",
                "payment_method": "cash",
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY="sup-bad-pay",
        ).status_code
        == 403
    )


@pytest.mark.django_db
def test_ac11_balanced_journal_and_reversal_immutability(p4_env):
    accts = seed_default_accounts(p4_env["org"])

    # Unbalanced journal must fail
    with pytest.raises(ValidationError):
        post_journal_entry(
            organization=p4_env["org"],
            plant=p4_env["plant"],
            entry_date=date(2026, 6, 30),
            description="Bad unbalanced entry",
            lines=[
                {"account": accts["5900"], "debit": Decimal("100.00")},
                {"account": accts["1000"], "credit": Decimal("90.00")},
            ],
            actor=p4_env["owner"],
        )

    je = post_journal_entry(
        organization=p4_env["org"],
        plant=p4_env["plant"],
        entry_date=date(2026, 6, 30),
        description="Office expense",
        lines=[
            {"account": accts["5900"], "debit": Decimal("250.00")},
            {"account": accts["1000"], "credit": Decimal("250.00")},
        ],
        actor=p4_env["owner"],
    )

    with pytest.raises(PermissionDenied):
        je.delete()

    rev = reverse_journal_entry(
        entry=je,
        reversal_date=date(2026, 7, 1),
        reason="Entered wrong expense account",
        actor=p4_env["owner"],
    )
    je.refresh_from_db()
    assert je.status == JournalStatus.REVERSED
    assert rev.reversal_of_id == je.pk
    assert JournalEntry.objects.count() == 2


@pytest.mark.django_db
def test_advance_recovery_prevents_double_counting_and_bulk_batch(p4_env):
    rec = generate_payroll_period(period=p4_env["period"], actor=p4_env["accountant"])[0]
    adv = EmployeeAdvance.objects.create(
        organization=p4_env["org"],
        plant=p4_env["plant"],
        advance_no="ADV-001",
        employee=p4_env["emp"],
        advance_date=date(2026, 6, 5),
        amount=Decimal("2000.00"),
    )
    apply_advance_recovery(
        record=rec, advance=adv, amount=Decimal("2000.00"), actor=p4_env["accountant"]
    )
    with pytest.raises(ValidationError):
        apply_advance_recovery(
            record=rec, advance=adv, amount=Decimal("500.00"), actor=p4_env["accountant"]
        )
    rec.refresh_from_db()
    assert rec.net_payable == Decimal("8000.00")

    approve_payroll_record(
        record=rec, actor=p4_env["owner"], acknowledge_missing_attendance=True
    )
    pay = record_salary_payment(
        payroll_record=rec,
        amount=Decimal("8000.00"),
        payment_date=date(2026, 7, 5),
        payment_method=PaymentMethod.CASH,
        reference_no="CASH-01",
        idempotency_key="direct-adv-test",
        actor=p4_env["accountant"],
    )
    assert pay.amount == Decimal("8000.00")
    rec.refresh_from_db()
    assert rec.status == PayrollStatus.PAID

    # Reversal via API restores pending balance cleanly
    owner_client = APIClient()
    owner_client.force_authenticate(user=p4_env["owner"])
    rev_res = owner_client.post(
        f"/api/v1/payroll/payments/{pay.pk}/reverse/",
        {"reason": "Duplicate voucher entered"},
        format="json",
    )
    assert rev_res.status_code == 200
    rec.refresh_from_db()
    assert rec.paid_amount == Decimal("0.00")
    assert rec.status == PayrollStatus.APPROVED
    assert PaymentBatch.objects.count() == 0
