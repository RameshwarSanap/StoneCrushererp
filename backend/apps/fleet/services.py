"""Fleet services including eligibility enforcement & exclusive driver assignments."""
from datetime import date
from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.audit.services import log_audit_event
from apps.employees.models import DriverVerificationStatus, EmploymentStatus
from apps.organizations.models import OrganizationSettings

from .models import Driver, DriverAssignment, Vehicle


def validate_driver_eligibility(
    *,
    driver: Driver,
    require_verified_for_assignment: bool = True,
) -> None:
    """Ensure driver is active, linked Employee is active Driver, and verification allows use."""
    if not driver.is_active or driver.status != "active":
        raise ValidationError(f"Driver {driver.full_name} is inactive and cannot be selected.")

    if driver.employee_id is not None:
        emp = driver.employee
        if not emp.is_active or emp.status != EmploymentStatus.ACTIVE:
            raise ValidationError(
                f"Employee {emp.employee_code} ({emp.full_name}) is not active."
            )
        if not emp.designation_ref_id or not emp.designation_ref.is_driver_role:
            raise ValidationError(
                f"Employee {emp.employee_code} does not hold an active Driver designation."
            )
        profile = getattr(emp, "driver_profile", None)
        if profile is not None:
            if not profile.is_active:
                raise ValidationError(f"Driver profile for {emp.employee_code} is inactive.")
            if profile.verification_status == DriverVerificationStatus.SUSPENDED:
                raise ValidationError(
                    f"Driver {emp.full_name} is suspended and cannot be assigned."
                )
            if (
                require_verified_for_assignment
                and profile.verification_status == DriverVerificationStatus.PENDING_VERIFICATION
            ):
                org_settings = OrganizationSettings.objects.filter(
                    organization_id=driver.organization_id
                ).first()
                allow_unverified = (
                    org_settings.allow_unverified_driver_assignment if org_settings else False
                )
                if not allow_unverified:
                    raise ValidationError(
                        f"Driver {emp.full_name} is pending licence verification and cannot be "
                        "assigned until verified (or policy allows unverified assignments)."
                    )


def assign_driver_to_vehicle(
    *,
    vehicle: Vehicle,
    driver: Driver,
    start_date: date,
    is_exclusive: bool = True,
    actor: Any,
    request: Any | None = None,
) -> DriverAssignment:
    if vehicle.organization_id != driver.organization_id:
        raise ValidationError("Vehicle and driver must belong to the same organization.")

    validate_driver_eligibility(driver=driver, require_verified_for_assignment=True)

    with transaction.atomic():
        if is_exclusive:
            if DriverAssignment.objects.filter(
                vehicle=vehicle, is_active=True, is_exclusive=True
            ).exists():
                raise ValidationError(
                    f"Vehicle {vehicle.registration_no} already has an active exclusive driver."
                )
            if DriverAssignment.objects.filter(
                driver=driver, is_active=True, is_exclusive=True
            ).exists():
                raise ValidationError(
                    f"Driver {driver.full_name} is already exclusively assigned to another vehicle."
                )

        assignment = DriverAssignment.objects.create(
            organization=vehicle.organization,
            plant=vehicle.plant,
            vehicle=vehicle,
            driver=driver,
            start_date=start_date,
            is_exclusive=is_exclusive,
            is_active=True,
            created_by=actor if actor and getattr(actor, "is_authenticated", False) else None,
            updated_by=actor if actor and getattr(actor, "is_authenticated", False) else None,
        )
        log_audit_event(
            action="fleet.driver_assigned",
            entity_type="driver_assignment",
            entity_id=str(assignment.pk),
            actor=actor,
            organization=vehicle.organization,
            plant=vehicle.plant,
            new_values={
                "vehicle": vehicle.registration_no,
                "driver": driver.driver_code,
                "is_exclusive": is_exclusive,
            },
            request=request,
        )
    return assignment
