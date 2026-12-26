"""Mandatory tests 1-12: Employee Designation & Automatic Driver Integration."""
from datetime import date
from decimal import Decimal
from importlib import import_module

import pytest
from django.apps import apps
from django.core.management import call_command
from django.db import IntegrityError, transaction
from rest_framework.test import APIClient

from apps.accounts.models import Role, RoleCode, User, UserPlantRole
from apps.attendance.models import Attendance, AttendanceStatus
from apps.employees.models import (
    Designation,
    DriverProfile,
    DriverVerificationStatus,
    Employee,
    SalaryType,
)
from apps.employees.services import seed_default_designations
from apps.fleet.models import Driver, DriverAssignment, Vehicle, VehicleTrip, VehicleType
from apps.fuel.models import FuelTank, FuelTransaction, FuelTxnType
from apps.organizations.models import Organization, OrganizationSettings, Plant
from apps.payroll.models import PayrollPeriod, PayrollRecord
from apps.payroll.services import generate_payroll_period
from apps.reports.catalog import generate_report_table
from apps.reports.dashboard import compute_dashboard_summary
from apps.reports.exporters import build_pdf_report, build_xlsx_report


@pytest.fixture
def integration_env(db):
    call_command("seed_rbac")
    roles = {r.code: r for r in Role.objects.all()}

    org = Organization.objects.create(name="Sahyadri Infra", slug="sahyadri-infra")
    OrganizationSettings.objects.create(
        organization=org,
        allow_unverified_driver_assignment=False,
    )
    p1 = Plant.objects.create(organization=org, code="P1", name="Plant 1")
    p2 = Plant.objects.create(organization=org, code="P2", name="Plant 2")
    seed_default_designations(org)

    other_org = Organization.objects.create(name="Other Corp", slug="other-corp")
    OrganizationSettings.objects.create(organization=other_org)
    other_p = Plant.objects.create(organization=other_org, code="OX", name="Other Plant")
    seed_default_designations(other_org)

    owner = User.objects.create_user(
        email="owner@infra.test",
        password="StrongPassword!123",
        full_name="Owner",
        organization=org,
    )
    UserPlantRole.objects.create(user=owner, plant=p1, role=roles[RoleCode.OWNER])

    supervisor = User.objects.create_user(
        email="sup@infra.test",
        password="StrongPassword!123",
        full_name="Supervisor",
        organization=org,
    )
    UserPlantRole.objects.create(user=supervisor, plant=p1, role=roles[RoleCode.SUPERVISOR])

    p2_owner = User.objects.create_user(
        email="p2owner@infra.test",
        password="StrongPassword!123",
        full_name="P2 Owner",
        organization=org,
    )
    UserPlantRole.objects.create(user=p2_owner, plant=p2, role=roles[RoleCode.OWNER])

    vehicle1 = Vehicle.objects.create(
        organization=org,
        plant=p1,
        registration_no="MH-12-DR-1001",
        vehicle_type=VehicleType.DUMPER,
        odometer_km=Decimal("5000.000"),
    )
    vehicle2 = Vehicle.objects.create(
        organization=org,
        plant=p1,
        registration_no="MH-12-DR-1002",
        vehicle_type=VehicleType.TRUCK,
        odometer_km=Decimal("1000.000"),
    )
    tank1 = FuelTank.objects.create(
        organization=org,
        plant=p1,
        code="T1",
        name="Main Tank",
        capacity_l=Decimal("5000.000"),
        current_level_l=Decimal("2000.000"),
    )

    desigs = {d.code: d for d in Designation.objects.filter(organization=org)}
    return {
        "org": org,
        "other_org": other_org,
        "other_p": other_p,
        "p1": p1,
        "p2": p2,
        "owner": owner,
        "supervisor": supervisor,
        "p2_owner": p2_owner,
        "vehicle1": vehicle1,
        "vehicle2": vehicle2,
        "tank1": tank1,
        "desigs": desigs,
    }


def _client_for(user: User) -> APIClient:
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.mark.django_db
def test_1_and_2_add_driver_vs_helper(integration_env):
    owner_client = _client_for(integration_env["owner"])
    p1 = integration_env["p1"]
    desigs = integration_env["desigs"]

    # Scenario 1: Add Driver employee -> auto-creates DriverProfile + fleet.Driver
    res_drv = owner_client.post(
        "/api/v1/employees/",
        {
            "full_name": "Vikram Jadhav",
            "mobile_number": "9876543210",
            "designation_ref": str(desigs["driver"].pk),
            "employment_type": "daily_wage",
            "salary_type": "monthly",
            "joining_date": "2026-01-01",
            "plant": str(p1.pk),
            "initial_rate_amount": "650.00",
            "salary_effective_from": "2026-01-01",
            "driver_profile": {
                "licence_number": "MH12-2026-111111",
                "licence_category": "HMV",
                "licence_expiry_date": "2030-12-31",
                "driving_experience": "7.5",
                "verification_status": DriverVerificationStatus.VERIFIED,
            },
            "assigned_vehicle": str(integration_env["vehicle1"].pk),
        },
        format="json",
    )
    assert res_drv.status_code == 201, res_drv.data
    emp_code = res_drv.data["employee_code"]
    assert res_drv.data["is_driver"] is True
    assert res_drv.data["driver_profile_info"]["licence_number"] == "MH12-2026-111111"
    assert res_drv.data["current_rate"]["rate_amount"] == "650.00"

    # Immediately visible in Drivers module with same employee code
    drv_list = owner_client.get(f"/api/v1/drivers/?plant={p1.pk}&eligible_only=1")
    assert drv_list.status_code == 200
    assert drv_list.data["count"] == 1
    row = drv_list.data["results"][0]
    assert row["employee_code"] == emp_code
    assert row["full_name"] == "Vikram Jadhav"
    assert row["mobile_number"] == "9876543210"
    assert row["assigned_vehicle"]["registration_no"] == "MH-12-DR-1001"
    assert row["current_rate"]["rate_amount"] == "650.00"

    # Manual POST /api/v1/drivers/ is blocked (single source of truth)
    manual = owner_client.post("/api/v1/drivers/", {"full_name": "Dup"}, format="json")
    assert manual.status_code == 400

    # Scenario 2: Add Helper -> does NOT appear in Drivers module
    res_hlp = owner_client.post(
        "/api/v1/employees/",
        {
            "full_name": "Raju Pawar",
            "designation_ref": str(desigs["helper"].pk),
            "employment_type": "daily_wage",
            "salary_type": "monthly",
            "joining_date": "2026-01-01",
            "plant": str(p1.pk),
            "initial_rate_amount": "450.00",
        },
        format="json",
    )
    assert res_hlp.status_code == 201
    assert res_hlp.data["is_driver"] is False
    assert not DriverProfile.objects.filter(employee_id=res_hlp.data["id"]).exists()
    assert not Driver.objects.filter(employee_id=res_hlp.data["id"]).exists()
    assert owner_client.get(f"/api/v1/drivers/?plant={p1.pk}").data["count"] == 1


@pytest.mark.django_db
def test_3_4_5_6_designation_changes_sync_and_deactivate(integration_env):
    owner_client = _client_for(integration_env["owner"])
    p1 = integration_env["p1"]
    desigs = integration_env["desigs"]

    # Create Helper first
    res = owner_client.post(
        "/api/v1/employees/",
        {
            "full_name": "Sagar Kale",
            "mobile_number": "9000000001",
            "designation_ref": str(desigs["helper"].pk),
            "employment_type": "daily_wage",
            "salary_type": "monthly",
            "joining_date": "2026-01-01",
            "plant": str(p1.pk),
            "initial_rate_amount": "500.00",
        },
        format="json",
    )
    emp_id = res.data["id"]

    # Scenario 3: Helper -> Driver
    promoted = owner_client.patch(
        f"/api/v1/employees/{emp_id}/",
        {
            "designation_ref": str(desigs["driver"].pk),
            "driver_profile": {
                "licence_number": "MH12-2026-222222",
                "verification_status": DriverVerificationStatus.VERIFIED,
            },
        },
        format="json",
    )
    assert promoted.status_code == 200
    assert promoted.data["is_driver"] is True
    drv_rows = owner_client.get(f"/api/v1/drivers/?plant={p1.pk}&eligible_only=1").data["results"]
    assert len(drv_rows) == 1
    fleet_drv_id = drv_rows[0]["id"]

    # Assign vehicle + record a trip and fuel entry (history to preserve)
    assign_res = owner_client.post(
        "/api/v1/driver-assignments/",
        {
            "vehicle": str(integration_env["vehicle1"].pk),
            "driver": fleet_drv_id,
            "start_date": "2026-01-10",
            "is_exclusive": True,
        },
        format="json",
    )
    assert assign_res.status_code == 201
    trip_res = owner_client.post(
        "/api/v1/trips/",
        {
            "plant": str(p1.pk),
            "vehicle": str(integration_env["vehicle1"].pk),
            "driver": fleet_drv_id,
            "trip_date": "2026-01-11",
            "origin": "Quarry",
            "destination": "Site A",
            "start_odometer": "100",
            "end_odometer": "140",
        },
        format="json",
    )
    assert trip_res.status_code == 201
    assert trip_res.data["distance_km"] == "40.000"

    fuel_res = owner_client.post(
        "/api/v1/fuel/transactions/",
        {
            "txn_date": "2026-01-11",
            "txn_type": FuelTxnType.DIRECT_EXTERNAL,
            "vehicle": str(integration_env["vehicle1"].pk),
            "driver": fleet_drv_id,
            "quantity_litres": "50.000",
            "price_per_litre": "95.0000",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="fuel-driver-sync-test-1",
    )
    assert fuel_res.status_code == 201

    # Scenario 5: Update name & mobile -> Drivers module reflects immediately
    owner_client.patch(
        f"/api/v1/employees/{emp_id}/",
        {"full_name": "Sagar M. Kale", "mobile_number": "9111111111"},
        format="json",
    )
    synced = owner_client.get(f"/api/v1/drivers/{fleet_drv_id}/").data
    assert synced["full_name"] == "Sagar M. Kale"
    assert synced["mobile_number"] == "9111111111"

    # Scenario 4: Driver -> Helper -> removed from active drivers, assignment closed,
    # historical DriverProfile, DriverAssignment, VehicleTrip & FuelTransaction preserved!
    demoted = owner_client.patch(
        f"/api/v1/employees/{emp_id}/",
        {"designation_ref": str(desigs["helper"].pk)},
        format="json",
    )
    assert demoted.status_code == 200
    assert demoted.data["is_driver"] is False
    assert owner_client.get(f"/api/v1/drivers/?plant={p1.pk}&eligible_only=1").data["count"] == 0
    assert DriverProfile.objects.filter(employee_id=emp_id, is_active=False).exists()
    assert not DriverAssignment.objects.filter(driver_id=fleet_drv_id, is_active=True).exists()
    assert DriverAssignment.objects.filter(driver_id=fleet_drv_id).count() == 1
    assert VehicleTrip.objects.filter(driver_id=fleet_drv_id).count() == 1
    assert FuelTransaction.objects.filter(driver_id=fleet_drv_id).count() == 1

    # Scenario 6: Promote back, then deactivate -> removed from eligible & blocked from new txns
    owner_client.patch(
        f"/api/v1/employees/{emp_id}/",
        {
            "designation_ref": str(desigs["driver"].pk),
            "driver_profile": {"verification_status": DriverVerificationStatus.VERIFIED},
        },
        format="json",
    )
    assert owner_client.get(f"/api/v1/drivers/?plant={p1.pk}&eligible_only=1").data["count"] == 1
    deact = owner_client.post(f"/api/v1/employees/{emp_id}/deactivate/", {"reason": "Resigned"})
    assert deact.status_code == 200
    assert owner_client.get(f"/api/v1/drivers/?plant={p1.pk}&eligible_only=1").data["count"] == 0

    blocked_assign = owner_client.post(
        "/api/v1/driver-assignments/",
        {
            "vehicle": str(integration_env["vehicle2"].pk),
            "driver": fleet_drv_id,
            "start_date": "2026-01-12",
        },
        format="json",
    )
    assert blocked_assign.status_code == 400

    blocked_trip = owner_client.post(
        "/api/v1/trips/",
        {
            "plant": str(p1.pk),
            "vehicle": str(integration_env["vehicle2"].pk),
            "driver": fleet_drv_id,
            "trip_date": "2026-01-12",
            "origin": "A",
            "destination": "B",
        },
        format="json",
    )
    assert blocked_trip.status_code == 400

    blocked_fuel = owner_client.post(
        "/api/v1/fuel/transactions/",
        {
            "txn_date": "2026-01-12",
            "txn_type": FuelTxnType.DIRECT_EXTERNAL,
            "vehicle": str(integration_env["vehicle2"].pk),
            "driver": fleet_drv_id,
            "quantity_litres": "10.000",
            "price_per_litre": "95.0000",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="fuel-inactive-driver-1",
    )
    assert blocked_fuel.status_code == 400


@pytest.mark.django_db
def test_7_8_9_payroll_single_identity_unique_profile_and_rollback(integration_env):
    owner_client = _client_for(integration_env["owner"])
    p1 = integration_env["p1"]
    desigs = integration_env["desigs"]

    res = owner_client.post(
        "/api/v1/employees/",
        {
            "full_name": "Ganesh Shinde",
            "designation_ref": str(desigs["driver"].pk),
            "employment_type": "daily_wage",
            "salary_type": "monthly",
            "joining_date": "2026-02-01",
            "plant": str(p1.pk),
            "initial_rate_amount": "500.00",
            "salary_effective_from": "2026-02-01",
            "driver_profile": {
                "licence_number": "MH12-2026-333333",
                "verification_status": DriverVerificationStatus.VERIFIED,
            },
        },
        format="json",
    )
    assert res.status_code == 201
    emp = Employee.objects.get(pk=res.data["id"])

    # Scenario 7: Attendance & Payroll use exact same Employee record
    Attendance.objects.create(
        organization=integration_env["org"],
        plant=p1,
        employee=emp,
        attendance_date=date(2026, 2, 2),
        status=AttendanceStatus.PRESENT,
        payable_units=Decimal("1.00"),
    )
    period = PayrollPeriod.objects.create(
        organization=integration_env["org"],
        plant=p1,
        year=2026,
        month=2,
    )
    generate_payroll_period(period=period, actor=integration_env["owner"])
    assert PayrollRecord.objects.filter(payroll_period=period, employee=emp).count() == 1
    assert Employee.objects.filter(organization=integration_env["org"]).count() == 1

    # Scenario 8: Duplicate DriverProfile blocked by OneToOne DB constraint
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            DriverProfile.objects.create(
                organization=integration_env["org"],
                plant=p1,
                employee=emp,
                licence_number="DUP",
            )

    # Scenario 9: Atomic rollback when assigning unverified driver during onboarding fails
    before_count = Employee.objects.count()
    before_prof_count = DriverProfile.objects.count()
    fail_res = owner_client.post(
        "/api/v1/employees/",
        {
            "full_name": "Rollback Test Driver",
            "designation_ref": str(desigs["driver"].pk),
            "employment_type": "daily_wage",
            "salary_type": "monthly",
            "joining_date": "2026-02-01",
            "plant": str(p1.pk),
            "initial_rate_amount": "500.00",
            "driver_profile": {
                "verification_status": DriverVerificationStatus.PENDING_VERIFICATION,
            },
            "assigned_vehicle": str(integration_env["vehicle1"].pk),
        },
        format="json",
    )
    assert fail_res.status_code == 400
    assert Employee.objects.count() == before_count
    assert DriverProfile.objects.count() == before_prof_count


@pytest.mark.django_db
def test_10_migration_0003_links_exact_code_only_and_preserves_name_only():
    org = Organization.objects.create(name="Mig Test Org", slug="mig-test-org")
    p1 = Plant.objects.create(organization=org, code="MP1", name="Mig Plant")

    emp_exact = Employee.objects.create(
        organization=org,
        plant=p1,
        employee_code="EMP-EXACT-1",
        full_name="Mahesh K",
        designation="Driver",
        salary_type=SalaryType.DAILY_WAGE,
        joining_date=date(2025, 1, 1),
    )
    drv_exact = Driver.objects.create(
        organization=org,
        plant=p1,
        driver_code="EMP-EXACT-1",
        full_name="Mahesh K",
        licence_number="MH12-9999",
    )

    emp_name_only = Employee.objects.create(
        organization=org,
        plant=p1,
        employee_code="EMP-OTHER-2",
        full_name="Amit Sharma",
        designation="Custom Welder",
        salary_type=SalaryType.DAILY_WAGE,
        joining_date=date(2025, 1, 1),
    )
    drv_name_only = Driver.objects.create(
        organization=org,
        plant=p1,
        driver_code="OLD-DRV-99",
        full_name="Amit Sharma",  # SAME name, DIFFERENT code -> must NOT auto-merge!
    )

    mig = import_module(
        "apps.employees.migrations.0003_migrate_designations_and_link_drivers"
    )
    mig.forward_migrate(apps, None)

    emp_exact.refresh_from_db()
    drv_exact.refresh_from_db()
    emp_name_only.refresh_from_db()
    drv_name_only.refresh_from_db()

    assert emp_exact.designation_ref.code == "driver"
    assert drv_exact.employee_id == emp_exact.pk
    assert DriverProfile.objects.filter(employee=emp_exact).exists()
    assert emp_name_only.designation_ref.name == "Custom Welder"
    assert emp_name_only.designation_ref.is_driver_role is False
    assert drv_name_only.employee_id is None  # Preserved safely for admin review


@pytest.mark.django_db
def test_11_and_12_rbac_isolation_and_no_double_counting_reports(integration_env):
    owner_client = _client_for(integration_env["owner"])
    sup_client = _client_for(integration_env["supervisor"])
    p2_client = _client_for(integration_env["p2_owner"])
    p1 = integration_env["p1"]
    desigs = integration_env["desigs"]

    # Create 1 Driver + 1 Helper in P1
    drv_res = owner_client.post(
        "/api/v1/employees/",
        {
            "full_name": "P1 Driver",
            "designation_ref": str(desigs["driver"].pk),
            "employment_type": "daily_wage",
            "salary_type": "monthly",
            "joining_date": "2026-01-01",
            "plant": str(p1.pk),
            "initial_rate_amount": "600.00",
            "driver_profile": {
                "licence_number": "MH12-2026-444444",
                "verification_status": DriverVerificationStatus.VERIFIED,
            },
        },
        format="json",
    )
    owner_client.post(
        "/api/v1/employees/",
        {
            "full_name": "P1 Helper",
            "designation_ref": str(desigs["helper"].pk),
            "employment_type": "daily_wage",
            "salary_type": "monthly",
            "joining_date": "2026-01-01",
            "plant": str(p1.pk),
            "initial_rate_amount": "400.00",
        },
        format="json",
    )
    drv_profile_id = drv_res.data["driver_profile_info"]["id"]
    fleet_driver_id = drv_res.data["driver_profile_info"]["fleet_driver_id"]

    # Scenario 11: RBAC & cross-plant isolation
    assert sup_client.post("/api/v1/designations/", {"code": "x", "name": "X"}).status_code == 403
    assert sup_client.patch(
        f"/api/v1/driver-profiles/{drv_profile_id}/",
        {"licence_number": "HACK"},
        format="json",
    ).status_code == 403
    assert p2_client.get(f"/api/v1/driver-profiles/{drv_profile_id}/").status_code == 404
    assert p2_client.get(f"/api/v1/drivers/{fleet_driver_id}/").status_code == 404
    assert p2_client.get("/api/v1/employees/summary-counts/").data["total"] == 0

    # Summary counts & supervisor salary masking on Drivers endpoint
    counts = owner_client.get(f"/api/v1/employees/summary-counts/?plant={p1.pk}").data
    assert counts["total"] == 2
    assert counts["drivers"] == 1
    assert counts["helpers"] == 1
    sup_drv = sup_client.get(f"/api/v1/drivers/{fleet_driver_id}/").data
    assert sup_drv["current_rate"] is None

    # Scenario 12: Dashboard & Excel/PDF reports do NOT double-count drivers as employees
    dash = compute_dashboard_summary(
        organization_id=integration_env["org"].pk,
        plant_ids={p1.pk},
        include_finance=True,
    )
    assert dash["operational"]["active_employees"] == 2

    for emp in Employee.objects.filter(plant=p1):
        Attendance.objects.create(
            organization=integration_env["org"],
            plant=p1,
            employee=emp,
            attendance_date=date(2026, 3, 1),
            status=AttendanceStatus.PRESENT,
            payable_units=Decimal("1.00"),
        )
    pr_period = PayrollPeriod.objects.create(
        organization=integration_env["org"],
        plant=p1,
        year=2026,
        month=3,
    )
    generate_payroll_period(period=pr_period, actor=integration_env["owner"])

    att_title, att_hdrs, att_rows = generate_report_table(
        report_type="attendance",
        organization_id=integration_env["org"].pk,
        plant_ids={p1.pk},
        date_from=date(2026, 3, 1),
        date_to=date(2026, 3, 1),
    )
    assert len(att_rows) == 2
    assert len(build_xlsx_report(title=att_title, headers=att_hdrs, rows=att_rows)) > 100
    assert len(build_pdf_report(title=att_title, headers=att_hdrs, rows=att_rows)) > 100

    pr_title, pr_hdrs, pr_rows = generate_report_table(
        report_type="monthly_payroll",
        organization_id=integration_env["org"].pk,
        plant_ids={p1.pk},
    )
    assert len(pr_rows) == 2
    assert len(build_xlsx_report(title=pr_title, headers=pr_hdrs, rows=pr_rows)) > 100
    assert len(build_pdf_report(title=pr_title, headers=pr_hdrs, rows=pr_rows)) > 100
