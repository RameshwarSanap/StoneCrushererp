"""Business services for Designations, Employee lifecycle, salary history & Driver sync."""
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit.services import log_audit_event
from apps.organizations.models import Organization, Plant
from common.constants import round_money

from .models import (
    Designation,
    DesignationCategory,
    DriverProfile,
    DriverVerificationStatus,
    Employee,
    EmployeeSalaryRate,
    EmploymentStatus,
)

# (code, name, category, is_driver_role)
DEFAULT_DESIGNATIONS: list[tuple[str, str, str, bool]] = [
    ("driver", "Driver", DesignationCategory.DRIVER, True),
    ("helper", "Helper", DesignationCategory.HELPER, False),
    ("crusher_operator", "Crusher Operator", DesignationCategory.OPERATOR, False),
    ("jcb_operator", "JCB Operator", DesignationCategory.OPERATOR, False),
    ("excavator_operator", "Excavator Operator", DesignationCategory.OPERATOR, False),
    ("loader_operator", "Loader Operator", DesignationCategory.OPERATOR, False),
    ("machine_operator", "Machine Operator", DesignationCategory.OPERATOR, False),
    ("supervisor", "Supervisor", DesignationCategory.STAFF, False),
    ("manager", "Manager", DesignationCategory.STAFF, False),
    ("accountant", "Accountant", DesignationCategory.STAFF, False),
    ("mechanic", "Mechanic", DesignationCategory.OTHER, False),
    ("electrician", "Electrician", DesignationCategory.OTHER, False),
    ("security_guard", "Security Guard", DesignationCategory.OTHER, False),
    ("office_staff", "Office Staff", DesignationCategory.STAFF, False),
    ("labour", "Labour", DesignationCategory.OTHER, False),
    ("other", "Other", DesignationCategory.OTHER, False),
]


def seed_default_designations(organization: Organization) -> dict[str, Designation]:
    """Idempotently seed all 16 default designations for an organization."""
    result: dict[str, Designation] = {}
    for code, name, category, is_driver_role in DEFAULT_DESIGNATIONS:
        desig, _ = Designation.objects.get_or_create(
            organization=organization,
            code=code,
            defaults={
                "name": name,
                "category": category,
                "is_driver_role": is_driver_role,
                "is_system": True,
                "is_active": True,
            },
        )
        result[code] = desig
    return result


def generate_next_employee_code(organization: Organization) -> str:
    """Generate the next collision-free unique employee code (`EMP-0001`, ...)."""
    existing_codes = set(
        Employee.objects.filter(organization=organization).values_list("employee_code", flat=True)
    )
    seq = len(existing_codes) + 1
    while True:
        candidate = f"EMP-{seq:04d}"
        if candidate not in existing_codes:
            return candidate
        seq += 1


def _close_active_vehicle_assignments(*, employee: Employee, actor: Any) -> int:
    """Safely close active DriverAssignments without deleting historical records."""
    from apps.fleet.models import Driver, DriverAssignment

    fleet_driver = Driver.objects.filter(employee=employee).first()
    if fleet_driver is None:
        return 0
    today = timezone.now().date()
    return DriverAssignment.objects.filter(driver=fleet_driver, is_active=True).update(
        is_active=False,
        end_date=today,
        updated_by=actor if actor and getattr(actor, "is_authenticated", False) else None,
    )


def _sync_fleet_driver_record(
    *,
    employee: Employee,
    profile: DriverProfile,
    actor: Any,
) -> Any:
    """Keep the legacy-compatible `fleet.Driver` mirror synced 1:1 with Employee/DriverProfile."""
    from apps.fleet.models import Driver

    is_eligible_active = (
        employee.is_active
        and employee.status == EmploymentStatus.ACTIVE
        and bool(employee.designation_ref_id and employee.designation_ref.is_driver_role)
        and profile.is_active
    )
    safe_actor = actor if actor and getattr(actor, "is_authenticated", False) else None

    fleet_driver = Driver.objects.filter(employee=employee).first()
    if fleet_driver is None:
        # Also safely check exact driver_code match ONLY if not linked to someone else
        candidate = Driver.objects.filter(
            organization_id=employee.organization_id,
            driver_code=employee.employee_code,
            employee__isnull=True,
        ).first()
        if candidate is not None:
            fleet_driver = candidate
            fleet_driver.employee = employee

    if fleet_driver is None:
        fleet_driver = Driver.objects.create(
            organization=employee.organization,
            plant=employee.plant,
            employee=employee,
            driver_code=employee.employee_code,
            full_name=employee.full_name,
            mobile_number=employee.mobile_number,
            licence_number=profile.licence_number,
            licence_expiry=profile.licence_expiry_date,
            status="active" if is_eligible_active else "inactive",
            is_active=is_eligible_active,
            created_by=safe_actor,
            updated_by=safe_actor,
        )
    else:
        fleet_driver.plant = employee.plant
        fleet_driver.driver_code = employee.employee_code
        fleet_driver.full_name = employee.full_name
        fleet_driver.mobile_number = employee.mobile_number
        fleet_driver.licence_number = profile.licence_number
        fleet_driver.licence_expiry = profile.licence_expiry_date
        fleet_driver.status = "active" if is_eligible_active else "inactive"
        fleet_driver.is_active = is_eligible_active
        fleet_driver.updated_by = safe_actor
        fleet_driver.save(
            update_fields=[
                "employee",
                "plant",
                "driver_code",
                "full_name",
                "mobile_number",
                "licence_number",
                "licence_expiry",
                "status",
                "is_active",
                "updated_by",
                "updated_at",
            ]
        )
    return fleet_driver


def _resolve_driver_verification(
    *, licence_number: str, requested_status: str | None
) -> str:
    if requested_status in DriverVerificationStatus.values:
        if (
            requested_status == DriverVerificationStatus.VERIFIED
            and not licence_number.strip()
        ):
            return DriverVerificationStatus.PENDING_VERIFICATION
        return requested_status
    if licence_number.strip():
        return DriverVerificationStatus.PENDING_VERIFICATION
    return DriverVerificationStatus.PENDING_VERIFICATION


def synchronize_driver_state(
    *,
    employee: Employee,
    actor: Any,
    driver_data: dict[str, Any] | None = None,
    request: Any | None = None,
) -> DriverProfile | None:
    """Atomically create, activate, update, or deactivate linked DriverProfile & fleet.Driver.

    - Helper -> Driver: creates or reactivates DriverProfile + fleet.Driver.
    - Driver -> Helper / Inactive: deactivates DriverProfile + fleet.Driver (never deletes!)
      and safely closes active vehicle assignments.
    """
    is_driver_desig = bool(employee.designation_ref_id and employee.designation_ref.is_driver_role)
    is_active_emp = employee.is_active and employee.status == EmploymentStatus.ACTIVE
    safe_actor = actor if actor and getattr(actor, "is_authenticated", False) else None

    existing_profile = DriverProfile.objects.filter(employee=employee).first()

    if is_driver_desig:
        lic_no = (
            str(driver_data["licence_number"]).strip()
            if driver_data and "licence_number" in driver_data
            else (existing_profile.licence_number if existing_profile else "")
        )
        lic_cat = (
            str(driver_data["licence_category"]).strip()
            if driver_data and "licence_category" in driver_data
            else (existing_profile.licence_category if existing_profile else "")
        )
        lic_exp = (
            driver_data["licence_expiry_date"]
            if driver_data and "licence_expiry_date" in driver_data
            else (existing_profile.licence_expiry_date if existing_profile else None)
        )
        exp_yrs = (
            driver_data["driving_experience"]
            if driver_data and "driving_experience" in driver_data
            else (existing_profile.driving_experience if existing_profile else None)
        )
        ver_status = (
            _resolve_driver_verification(
                licence_number=lic_no,
                requested_status=driver_data.get("verification_status"),
            )
            if driver_data and "verification_status" in driver_data
            else (
                existing_profile.verification_status
                if existing_profile
                else DriverVerificationStatus.PENDING_VERIFICATION
            )
        )
        if not is_active_emp and ver_status == DriverVerificationStatus.VERIFIED:
            ver_status = DriverVerificationStatus.INACTIVE
        elif is_active_emp and ver_status == DriverVerificationStatus.INACTIVE:
            ver_status = (
                DriverVerificationStatus.VERIFIED
                if lic_no
                else DriverVerificationStatus.PENDING_VERIFICATION
            )
        prof_notes = (
            str(driver_data.get("notes", "")).strip()
            if driver_data and "notes" in driver_data
            else (existing_profile.notes if existing_profile else "")
        )

        if existing_profile is None:
            profile = DriverProfile.objects.create(
                organization=employee.organization,
                plant=employee.plant,
                employee=employee,
                licence_number=lic_no,
                licence_category=lic_cat,
                licence_expiry_date=lic_exp,
                driving_experience=exp_yrs,
                verification_status=ver_status,
                is_active=is_active_emp,
                notes=prof_notes,
                created_by=safe_actor,
                updated_by=safe_actor,
            )
            action = "driver_profile.auto_created"
        else:
            existing_profile.plant = employee.plant
            existing_profile.licence_number = lic_no
            existing_profile.licence_category = lic_cat
            existing_profile.licence_expiry_date = lic_exp
            existing_profile.driving_experience = exp_yrs
            existing_profile.verification_status = ver_status
            existing_profile.is_active = is_active_emp
            existing_profile.notes = prof_notes
            existing_profile.updated_by = safe_actor
            existing_profile.save()
            profile = existing_profile
            action = "driver_profile.synchronized"

        fleet_driver = _sync_fleet_driver_record(employee=employee, profile=profile, actor=actor)
        closed_assignments = 0
        if not is_active_emp:
            closed_assignments = _close_active_vehicle_assignments(employee=employee, actor=actor)

        log_audit_event(
            action=action,
            entity_type="driver_profile",
            entity_id=str(profile.pk),
            actor=actor,
            organization=employee.organization,
            plant=employee.plant,
            new_values={
                "employee_code": employee.employee_code,
                "is_active": profile.is_active,
                "verification_status": profile.verification_status,
                "closed_assignments": closed_assignments,
                "fleet_driver_id": str(fleet_driver.pk),
            },
            request=request,
        )
        return profile

    # Non-driver designation: preserve profile & history, deactivate, close active assignments
    if existing_profile is not None:
        closed_assignments = _close_active_vehicle_assignments(employee=employee, actor=actor)
        existing_profile.is_active = False
        existing_profile.verification_status = DriverVerificationStatus.INACTIVE
        existing_profile.updated_by = safe_actor
        existing_profile.save(
            update_fields=["is_active", "verification_status", "updated_by", "updated_at"]
        )
        _sync_fleet_driver_record(employee=employee, profile=existing_profile, actor=actor)
        log_audit_event(
            action="driver_profile.deactivated_by_designation_change",
            entity_type="driver_profile",
            entity_id=str(existing_profile.pk),
            actor=actor,
            organization=employee.organization,
            plant=employee.plant,
            new_values={
                "employee_code": employee.employee_code,
                "closed_assignments": closed_assignments,
            },
            request=request,
        )
        return existing_profile
    return None


def create_employee_with_profile(
    *,
    organization: Organization,
    plant: Plant,
    full_name: str,
    designation: Designation,
    employment_type: str,
    salary_type: str,
    joining_date: date,
    exit_date: date | None = None,
    actor: Any,
    employee_code: str = "",
    mobile_number: str = "",
    address: str = "",
    department: str = "Operations",
    status: str = EmploymentStatus.ACTIVE,
    emergency_contact: str = "",
    notes: str = "",
    initial_rate_amount: Decimal | None = None,
    initial_overtime_hourly_rate: Decimal = Decimal("0.00"),
    salary_effective_from: date | None = None,
    driver_data: dict[str, Any] | None = None,
    assigned_vehicle: Any | None = None,
    request: Any | None = None,
) -> Employee:
    """Create Employee + initial salary rate + DriverProfile (if Driver) in ONE atomic txn."""
    if designation.organization_id != organization.pk:
        raise ValidationError("Designation does not belong to this organization.")
    if plant.organization_id != organization.pk:
        raise ValidationError("Plant does not belong to this organization.")

    with transaction.atomic():
        code = employee_code.strip().upper() or generate_next_employee_code(organization)
        emp = Employee.objects.create(
            organization=organization,
            plant=plant,
            employee_code=code,
            full_name=full_name.strip(),
            mobile_number=mobile_number.strip(),
            address=address.strip(),
            designation_ref=designation,
            designation=designation.name,
            department=department.strip() or "Operations",
            employment_type=employment_type,
            salary_type=salary_type,
            joining_date=joining_date,
            exit_date=exit_date,
            status=status,
            is_active=status != EmploymentStatus.INACTIVE and status != EmploymentStatus.SEPARATED,
            emergency_contact=emergency_contact.strip(),
            notes=notes.strip(),
            created_by=actor if actor and getattr(actor, "is_authenticated", False) else None,
            updated_by=actor if actor and getattr(actor, "is_authenticated", False) else None,
        )

        if initial_rate_amount is not None:
            add_salary_rate(
                employee=emp,
                rate_type=salary_type,
                rate_amount=initial_rate_amount,
                overtime_hourly_rate=initial_overtime_hourly_rate,
                effective_from=salary_effective_from or joining_date,
                reason="Initial salary rate on onboarding",
                actor=actor,
                request=request,
            )

        profile = synchronize_driver_state(
            employee=emp,
            actor=actor,
            driver_data=driver_data or ({} if designation.is_driver_role else None),
            request=request,
        )

        if assigned_vehicle is not None and designation.is_driver_role and profile is not None:
            from apps.fleet.models import Driver
            from apps.fleet.services import assign_driver_to_vehicle

            fleet_driver = Driver.objects.get(employee=emp)
            assign_driver_to_vehicle(
                vehicle=assigned_vehicle,
                driver=fleet_driver,
                start_date=joining_date,
                is_exclusive=True,
                actor=actor,
                request=request,
            )

        log_audit_event(
            action="employee.created",
            entity_type="employee",
            entity_id=str(emp.pk),
            actor=actor,
            organization=organization,
            plant=plant,
            new_values={
                "employee_code": emp.employee_code,
                "full_name": emp.full_name,
                "designation_code": designation.code,
                "is_driver": designation.is_driver_role,
            },
            request=request,
        )
    return emp


def update_employee_with_sync(
    *,
    employee: Employee,
    validated_data: dict[str, Any],
    actor: Any,
    driver_data: dict[str, Any] | None = None,
    request: Any | None = None,
) -> Employee:
    """Update Employee and atomically synchronize DriverProfile / fleet.Driver / assignments."""
    with transaction.atomic():
        locked = Employee.objects.select_for_update().get(pk=employee.pk)
        previous = {
            "full_name": locked.full_name,
            "mobile_number": locked.mobile_number,
            "designation": locked.designation,
            "status": locked.status,
        }

        if "designation_ref" in validated_data and validated_data["designation_ref"] is not None:
            desig: Designation = validated_data["designation_ref"]
            if desig.organization_id != locked.organization_id:
                raise ValidationError("Designation does not belong to this organization.")
            locked.designation_ref = desig
            locked.designation = desig.name

        for field in (
            "full_name",
            "mobile_number",
            "address",
            "department",
            "employment_type",
            "salary_type",
            "joining_date",
            "status",
            "emergency_contact",
            "notes",
            "plant",
        ):
            if field in validated_data:
                setattr(locked, field, validated_data[field])

        if "status" in validated_data:
            locked.is_active = locked.status in (
                EmploymentStatus.ACTIVE,
                EmploymentStatus.ON_LEAVE,
            )

        locked.updated_by = actor if actor and getattr(actor, "is_authenticated", False) else None
        locked.save()

        synchronize_driver_state(
            employee=locked,
            actor=actor,
            driver_data=driver_data,
            request=request,
        )

        log_audit_event(
            action="employee.updated",
            entity_type="employee",
            entity_id=str(locked.pk),
            actor=actor,
            organization=locked.organization,
            plant=locked.plant,
            previous_values=previous,
            new_values={
                "full_name": locked.full_name,
                "mobile_number": locked.mobile_number,
                "designation": locked.designation,
                "status": locked.status,
            },
            request=request,
        )
    return locked


def update_driver_profile(
    *,
    profile: DriverProfile,
    driver_data: dict[str, Any],
    actor: Any,
    request: Any | None = None,
) -> DriverProfile:
    """Update driver-specific metadata without duplicating employee identity."""
    with transaction.atomic():
        locked = DriverProfile.objects.select_for_update().select_related(
            "employee", "employee__designation_ref"
        ).get(pk=profile.pk)
        for field in (
            "licence_number",
            "licence_category",
            "licence_expiry_date",
            "driving_experience",
            "notes",
        ):
            if field in driver_data:
                setattr(locked, field, driver_data[field])
        if "verification_status" in driver_data:
            locked.verification_status = _resolve_driver_verification(
                licence_number=locked.licence_number,
                requested_status=driver_data["verification_status"],
            )
        locked.updated_by = actor if actor and getattr(actor, "is_authenticated", False) else None
        locked.save()

        _sync_fleet_driver_record(employee=locked.employee, profile=locked, actor=actor)
        log_audit_event(
            action="driver_profile.updated",
            entity_type="driver_profile",
            entity_id=str(locked.pk),
            actor=actor,
            organization=locked.organization,
            plant=locked.plant,
            new_values={
                "licence_number": locked.licence_number,
                "verification_status": locked.verification_status,
            },
            request=request,
        )
    return locked


def add_salary_rate(
    *,
    employee: Employee,
    rate_type: str,
    rate_amount: Decimal,
    effective_from: date,
    overtime_hourly_rate: Decimal = Decimal("0.00"),
    reason: str = "",
    actor: Any,
    request: Any | None = None,
) -> EmployeeSalaryRate:
    """Append a new effective-dated salary rate without mutating past history."""
    amount = round_money(Decimal(rate_amount))
    ot_rate = round_money(Decimal(overtime_hourly_rate))
    if amount <= 0:
        raise ValidationError("Salary rate amount must be greater than zero.")
    if ot_rate < 0:
        raise ValidationError("Overtime hourly rate cannot be negative.")

    with transaction.atomic():
        locked_emp = Employee.objects.select_for_update().get(pk=employee.pk)

        if EmployeeSalaryRate.objects.filter(
            employee=locked_emp, effective_from__gte=effective_from
        ).exists():
            raise ValidationError(
                "A salary rate already exists on or after the selected effective date."
            )

        previous_rate = (
            EmployeeSalaryRate.objects.select_for_update()
            .filter(employee=locked_emp, effective_from__lt=effective_from)
            .order_by("-effective_from")
            .first()
        )
        prev_snapshot: dict[str, Any] = {}
        if previous_rate and previous_rate.effective_to is None:
            previous_rate.effective_to = effective_from - timedelta(days=1)
            previous_rate.save(update_fields=["effective_to"])
            prev_snapshot = {
                "previous_rate_id": str(previous_rate.pk),
                "previous_amount": str(previous_rate.rate_amount),
                "closed_effective_to": str(previous_rate.effective_to),
            }

        new_rate = EmployeeSalaryRate.objects.create(
            employee=locked_emp,
            rate_type=rate_type,
            rate_amount=amount,
            overtime_hourly_rate=ot_rate,
            effective_from=effective_from,
            reason=reason.strip(),
            created_by=actor if actor and actor.is_authenticated else None,
        )

        if locked_emp.salary_type != rate_type:
            locked_emp.salary_type = rate_type
            locked_emp.updated_by = actor
            locked_emp.save(update_fields=["salary_type", "updated_by", "updated_at"])

        log_audit_event(
            action="employee.salary_rate_added",
            entity_type="employee_salary_rate",
            entity_id=str(new_rate.pk),
            actor=actor,
            organization=locked_emp.organization,
            plant=locked_emp.plant,
            previous_values=prev_snapshot,
            new_values={
                "employee_code": locked_emp.employee_code,
                "rate_type": rate_type,
                "rate_amount": str(amount),
                "overtime_hourly_rate": str(ot_rate),
                "effective_from": str(effective_from),
            },
            reason=reason,
            request=request,
        )
    return new_rate


def get_effective_rate(employee: Employee, on_date: date) -> EmployeeSalaryRate | None:
    """Return the exact historical salary rate active for `employee` on `on_date`."""
    return (
        EmployeeSalaryRate.objects.filter(employee=employee, effective_from__lte=on_date)
        .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=on_date))
        .order_by("-effective_from")
        .first()
    )


def deactivate_employee(
    *,
    employee: Employee,
    actor: Any,
    reason: str = "",
    request: Any | None = None,
) -> Employee:
    """Deactivate employee, deactivate linked driver profile, and close active assignments."""
    with transaction.atomic():
        employee.is_active = False
        employee.status = EmploymentStatus.INACTIVE
        employee.updated_by = actor
        employee.save(update_fields=["is_active", "status", "updated_by", "updated_at"])
        synchronize_driver_state(employee=employee, actor=actor, request=request)
        log_audit_event(
            action="employee.deactivated",
            entity_type="employee",
            entity_id=str(employee.pk),
            actor=actor,
            organization=employee.organization,
            plant=employee.plant,
            new_values={"employee_code": employee.employee_code, "status": employee.status},
            reason=reason,
            request=request,
        )
    return employee
