"""Phase 3 tests: Employees, effective-dated salary rates, attendance & AC-13."""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from rest_framework.test import APIClient

from apps.accounts.models import Role, RoleCode, User, UserPlantRole
from apps.attendance.models import Attendance, AttendanceStatus, CorrectionStatus
from apps.attendance.services import lock_attendance_period
from apps.employees.models import Employee, EmployeeSalaryRate, SalaryType
from apps.employees.services import add_salary_rate, get_effective_rate
from apps.organizations.models import Organization, OrganizationSettings, Plant


@pytest.fixture
def phase3_env(db):
    call_command("seed_rbac")
    roles = {r.code: r for r in Role.objects.all()}

    org = Organization.objects.create(name="Sahyadri Crushers", slug="sahyadri-crushers")
    OrganizationSettings.objects.create(organization=org, allow_future_attendance=False)
    p1 = Plant.objects.create(organization=org, code="P1", name="Main Plant")
    p2 = Plant.objects.create(organization=org, code="P2", name="Quarry Plant")

    owner = User.objects.create_user(
        email="owner@sahyadri.test",
        password="StrongPassword!123",
        full_name="Owner",
        organization=org,
    )
    UserPlantRole.objects.create(user=owner, plant=p1, role=roles[RoleCode.OWNER])
    UserPlantRole.objects.create(user=owner, plant=p2, role=roles[RoleCode.OWNER])

    supervisor = User.objects.create_user(
        email="sup@sahyadri.test",
        password="StrongPassword!123",
        full_name="Supervisor",
        organization=org,
    )
    UserPlantRole.objects.create(user=supervisor, plant=p1, role=roles[RoleCode.SUPERVISOR])

    auditor = User.objects.create_user(
        email="aud@sahyadri.test",
        password="StrongPassword!123",
        full_name="Auditor",
        organization=org,
    )
    UserPlantRole.objects.create(user=auditor, plant=p1, role=roles[RoleCode.AUDITOR])

    emp1 = Employee.objects.create(
        organization=org,
        plant=p1,
        employee_code="EMP-001",
        full_name="Ramesh Patil",
        designation="Crusher Operator",
        employment_type="daily_wage",
        salary_type="daily_wage",
        joining_date=date(2026, 1, 1),
        emergency_contact="9999999999",
    )
    emp_p2 = Employee.objects.create(
        organization=org,
        plant=p2,
        employee_code="EMP-201",
        full_name="Suresh More",
        designation="Loader Driver",
        employment_type="daily_wage",
        salary_type="daily_wage",
        joining_date=date(2026, 1, 1),
    )
    return {
        "org": org,
        "p1": p1,
        "p2": p2,
        "owner": owner,
        "supervisor": supervisor,
        "auditor": auditor,
        "emp1": emp1,
        "emp_p2": emp_p2,
    }


@pytest.mark.django_db
def test_salary_rate_history_preserves_past_rates(phase3_env):
    emp = phase3_env["emp1"]
    owner = phase3_env["owner"]

    r1 = add_salary_rate(
        employee=emp,
        rate_type=SalaryType.DAILY_WAGE,
        rate_amount=Decimal("500.00"),
        effective_from=date(2026, 1, 1),
        reason="Initial wage",
        actor=owner,
    )
    r2 = add_salary_rate(
        employee=emp,
        rate_type=SalaryType.DAILY_WAGE,
        rate_amount=Decimal("600.00"),
        effective_from=date(2026, 7, 1),
        reason="Annual revision",
        actor=owner,
    )
    r1.refresh_from_db()
    assert r1.effective_to == date(2026, 6, 30)
    assert get_effective_rate(emp, date(2026, 3, 15)).rate_amount == Decimal("500.00")
    assert get_effective_rate(emp, date(2026, 7, 1)).rate_amount == Decimal("600.00")
    assert r2.effective_to is None

    # Overlapping backdated rate rejected
    with pytest.raises(ValidationError):
        add_salary_rate(
            employee=emp,
            rate_type=SalaryType.DAILY_WAGE,
            rate_amount=Decimal("550.00"),
            effective_from=date(2026, 5, 1),
            actor=owner,
        )

    # Salary history deletion blocked
    with pytest.raises(PermissionDenied):
        r1.delete()
    assert EmployeeSalaryRate.objects.filter(employee=emp).count() == 2


@pytest.mark.django_db
def test_role_based_field_masking_and_plant_isolation(phase3_env):
    add_salary_rate(
        employee=phase3_env["emp1"],
        rate_type=SalaryType.DAILY_WAGE,
        rate_amount=Decimal("500.00"),
        effective_from=date(2026, 1, 1),
        actor=phase3_env["owner"],
    )

    sup_client = APIClient()
    sup_client.force_authenticate(user=phase3_env["supervisor"])
    res = sup_client.get("/api/v1/employees/")
    assert res.status_code == 200
    assert res.data["count"] == 1  # Plant 2 employee hidden
    row = res.data["results"][0]
    assert "current_rate" not in row
    assert "emergency_contact" not in row
    rates_url = f"/api/v1/employees/{phase3_env['emp1'].pk}/salary-rates/"
    assert sup_client.get(rates_url).status_code == 403
    assert sup_client.get(f"/api/v1/employees/{phase3_env['emp_p2'].pk}/").status_code == 404

    owner_client = APIClient()
    owner_client.force_authenticate(user=phase3_env["owner"])
    owner_res = owner_client.get(f"/api/v1/employees/{phase3_env['emp1'].pk}/")
    assert owner_res.status_code == 200
    assert owner_res.data["current_rate"]["rate_amount"] == "500.00"


@pytest.mark.django_db
def test_ac13_duplicate_attendance_blocked_and_future_rejected(phase3_env):
    sup_client = APIClient()
    sup_client.force_authenticate(user=phase3_env["supervisor"])
    today = date.today()

    first = sup_client.post(
        "/api/v1/attendance/",
        {
            "employee": str(phase3_env["emp1"].pk),
            "attendance_date": str(today),
            "status": AttendanceStatus.PRESENT,
            "overtime_hours": "2.00",
        },
        format="json",
    )
    assert first.status_code == 201
    assert first.data["payable_units"] == "1.00"

    dup = sup_client.post(
        "/api/v1/attendance/",
        {
            "employee": str(phase3_env["emp1"].pk),
            "attendance_date": str(today),
            "status": AttendanceStatus.ABSENT,
        },
        format="json",
    )
    assert dup.status_code in (400, 409)

    # Verify DB-level unique constraint independently inside a savepoint
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Attendance.objects.create(
                organization=phase3_env["org"],
                plant=phase3_env["p1"],
                employee=phase3_env["emp1"],
                attendance_date=today,
                status=AttendanceStatus.ABSENT,
                payable_units=Decimal("0.00"),
            )

    # Future date rejected by policy
    future = sup_client.post(
        "/api/v1/attendance/",
        {
            "employee": str(phase3_env["emp1"].pk),
            "attendance_date": str(today + timedelta(days=5)),
            "status": AttendanceStatus.PRESENT,
        },
        format="json",
    )
    assert future.status_code == 400


@pytest.mark.django_db
def test_bulk_attendance_locking_and_correction_approval(phase3_env):
    sup_client = APIClient()
    sup_client.force_authenticate(user=phase3_env["supervisor"])
    owner_client = APIClient()
    owner_client.force_authenticate(user=phase3_env["owner"])

    target_date = date.today() - timedelta(days=1)
    bulk = sup_client.post(
        "/api/v1/attendance/bulk/",
        {
            "plant": str(phase3_env["p1"].pk),
            "attendance_date": str(target_date),
            "entries": [
                {
                    "employee_id": str(phase3_env["emp1"].pk),
                    "status": AttendanceStatus.HALF_DAY,
                    "overtime_hours": "1.50",
                }
            ],
        },
        format="json",
    )
    assert bulk.status_code == 200
    assert bulk.data["results"][0]["payable_units"] == "0.50"
    att_id = bulk.data["results"][0]["id"]

    # Lock attendance period
    locked_count = lock_attendance_period(
        plant=phase3_env["p1"],
        year=target_date.year,
        month=target_date.month,
        actor=phase3_env["owner"],
    )
    assert locked_count == 1

    # Direct edit on locked record must fail
    edit_locked = sup_client.patch(
        f"/api/v1/attendance/{att_id}/",
        {"status": AttendanceStatus.PRESENT},
        format="json",
    )
    assert edit_locked.status_code == 400

    # Submit correction request
    corr = sup_client.post(
        "/api/v1/attendance/corrections/",
        {
            "attendance": att_id,
            "requested_status": AttendanceStatus.PRESENT,
            "requested_overtime_hours": "2.00",
            "reason": "Worked full shift; supervisor mis-marked.",
        },
        format="json",
    )
    assert corr.status_code == 201
    corr_id = corr.data["id"]

    # Supervisor cannot self-approve their own correction
    self_approve = sup_client.post(f"/api/v1/attendance/corrections/{corr_id}/approve/")
    assert self_approve.status_code == 403

    # Owner approves correction -> updates Attendance atomically
    approved = owner_client.post(
        f"/api/v1/attendance/corrections/{corr_id}/approve/",
        {"review_note": "Verified gate register."},
        format="json",
    )
    assert approved.status_code == 200
    assert approved.data["status"] == CorrectionStatus.APPROVED

    att = Attendance.objects.get(pk=att_id)
    assert att.status == AttendanceStatus.PRESENT
    assert att.payable_units == Decimal("1.00")
    assert att.overtime_hours == Decimal("2.00")

    # Export all saved attendance (Excel & PDF) with plant isolation
    xlsx = owner_client.get("/api/v1/attendance/export/?export_format=xlsx")
    assert xlsx.status_code == 200
    assert "spreadsheetml" in xlsx["Content-Type"]
    assert xlsx.content.startswith(b"PK")

    pdf = owner_client.get("/api/v1/attendance/export/?export_format=pdf")
    assert pdf.status_code == 200
    assert pdf["Content-Type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")
