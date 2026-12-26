"""Attendance marking, period locking, and audited correction workflow services."""
import calendar
from datetime import date
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.services import log_audit_event
from apps.employees.models import Employee
from apps.organizations.models import OrganizationSettings, Plant

from .models import (
    PAYABLE_UNITS_BY_STATUS,
    Attendance,
    AttendanceCorrectionRequest,
    CorrectionStatus,
)


def _today_in_plant_tz(plant: Plant) -> date:
    tz = ZoneInfo(plant.timezone or "Asia/Kolkata")
    return timezone.now().astimezone(tz).date()


def validate_attendance_date(*, plant: Plant, target_date: date) -> None:
    settings_obj = OrganizationSettings.objects.filter(
        organization_id=plant.organization_id
    ).first()
    allow_future = settings_obj.allow_future_attendance if settings_obj else False
    if not allow_future and target_date > _today_in_plant_tz(plant):
        raise ValidationError("Future attendance dates are not permitted by plant policy.")


def compute_payable_units(status_code: str) -> Decimal:
    if status_code not in PAYABLE_UNITS_BY_STATUS:
        raise ValidationError(f"Invalid attendance status: {status_code}")
    return PAYABLE_UNITS_BY_STATUS[status_code]


def mark_single_attendance(
    *,
    employee: Employee,
    attendance_date: date,
    status_code: str,
    overtime_hours: Decimal = Decimal("0.00"),
    notes: str = "",
    actor: Any,
    request: Any | None = None,
) -> Attendance:
    """Create one attendance entry (DB unique constraint blocks duplicates)."""
    validate_attendance_date(plant=employee.plant, target_date=attendance_date)
    payable = compute_payable_units(status_code)
    if overtime_hours < 0 or overtime_hours > Decimal("16.00"):
        raise ValidationError("Overtime hours must be between 0 and 16.")

    if Attendance.objects.filter(employee=employee, attendance_date=attendance_date).exists():
        raise ValidationError(
            "Attendance already exists for this employee on the selected date."
        )

    record = Attendance.objects.create(
        organization=employee.organization,
        plant=employee.plant,
        employee=employee,
        attendance_date=attendance_date,
        status=status_code,
        payable_units=payable,
        overtime_hours=overtime_hours,
        notes=notes.strip(),
        created_by=actor,
        updated_by=actor,
    )
    log_audit_event(
        action="attendance.created",
        entity_type="attendance",
        entity_id=str(record.pk),
        actor=actor,
        organization=employee.organization,
        plant=employee.plant,
        new_values={
            "employee_code": employee.employee_code,
            "date": str(attendance_date),
            "status": status_code,
            "payable_units": str(payable),
            "overtime_hours": str(overtime_hours),
        },
        request=request,
    )
    from apps.payroll.services import refresh_employee_draft_payroll

    refresh_employee_draft_payroll(
        employee=employee,
        year=attendance_date.year,
        month=attendance_date.month,
        actor=actor,
    )
    return record


def mark_bulk_attendance(
    *,
    plant: Plant,
    attendance_date: date,
    entries: list[dict[str, Any]],
    actor: Any,
    request: Any | None = None,
) -> list[Attendance]:
    """Atomically create or update unlocked attendance rows for a plant & date."""
    validate_attendance_date(plant=plant, target_date=attendance_date)
    if not entries:
        raise ValidationError("At least one attendance entry is required.")

    emp_ids = [e["employee_id"] for e in entries]
    employees = {
        e.pk: e
        for e in Employee.objects.filter(
            pk__in=emp_ids,
            organization_id=plant.organization_id,
            plant_id=plant.pk,
            is_active=True,
        )
    }
    if len(employees) != len(set(emp_ids)):
        raise ValidationError("One or more employees do not belong to the selected active plant.")

    saved: list[Attendance] = []
    with transaction.atomic():
        for entry in entries:
            emp = employees[entry["employee_id"]]
            status_code = entry["status"]
            ot = Decimal(entry.get("overtime_hours", "0.00"))
            notes = str(entry.get("notes", "")).strip()
            payable = compute_payable_units(status_code)
            if ot < 0 or ot > Decimal("16.00"):
                raise ValidationError("Overtime hours must be between 0 and 16.")

            existing = (
                Attendance.objects.select_for_update()
                .filter(employee=emp, attendance_date=attendance_date)
                .first()
            )
            if existing:
                if existing.is_locked:
                    raise ValidationError(
                        f"Attendance for {emp.employee_code} on {attendance_date} is locked. "
                        "Submit a correction request instead."
                    )
                existing.status = status_code
                existing.payable_units = payable
                existing.overtime_hours = ot
                existing.notes = notes
                existing.updated_by = actor
                existing.save(
                    update_fields=[
                        "status",
                        "payable_units",
                        "overtime_hours",
                        "notes",
                        "updated_by",
                        "updated_at",
                    ]
                )
                saved.append(existing)
            else:
                saved.append(
                    Attendance.objects.create(
                        organization=plant.organization,
                        plant=plant,
                        employee=emp,
                        attendance_date=attendance_date,
                        status=status_code,
                        payable_units=payable,
                        overtime_hours=ot,
                        notes=notes,
                        created_by=actor,
                        updated_by=actor,
                    )
                )

        log_audit_event(
            action="attendance.bulk_marked",
            entity_type="plant",
            entity_id=str(plant.pk),
            actor=actor,
            organization=plant.organization,
            plant=plant,
            new_values={"date": str(attendance_date), "count": len(saved)},
            request=request,
        )
        from apps.payroll.services import refresh_employee_draft_payroll

        for emp in employees.values():
            refresh_employee_draft_payroll(
                employee=emp,
                year=attendance_date.year,
                month=attendance_date.month,
                actor=actor,
            )
    return saved


def lock_attendance_period(*, plant: Plant, year: int, month: int, actor: Any) -> int:
    """Lock every attendance record in a finalized payroll month for a plant."""
    last_day = calendar.monthrange(year, month)[1]
    start_date = date(year, month, 1)
    end_date = date(year, month, last_day)
    with transaction.atomic():
        count = Attendance.objects.filter(
            organization_id=plant.organization_id,
            plant_id=plant.pk,
            attendance_date__gte=start_date,
            attendance_date__lte=end_date,
            is_locked=False,
        ).update(is_locked=True, approved_by=actor, approved_at=timezone.now())
        log_audit_event(
            action="attendance.period_locked",
            entity_type="plant",
            entity_id=str(plant.pk),
            actor=actor,
            organization=plant.organization,
            plant=plant,
            new_values={"year": year, "month": month, "locked_rows": count},
        )
    return count


def review_correction_request(
    *,
    correction: AttendanceCorrectionRequest,
    approve: bool,
    actor: Any,
    review_note: str = "",
    request: Any | None = None,
) -> AttendanceCorrectionRequest:
    """Approve or reject an attendance correction with full before/after audit trail."""
    with transaction.atomic():
        corr = (
            AttendanceCorrectionRequest.objects.select_for_update()
            .select_related("attendance", "attendance__employee", "plant", "organization")
            .get(pk=correction.pk)
        )
        if corr.status != CorrectionStatus.PENDING:
            raise ValidationError("This correction request has already been reviewed.")
        if corr.requested_by_id == actor.pk:
            raise PermissionDenied("Self-approval of attendance corrections is not permitted.")

        att = Attendance.objects.select_for_update().get(pk=corr.attendance_id)
        prev_values = {
            "status": att.status,
            "payable_units": str(att.payable_units),
            "overtime_hours": str(att.overtime_hours),
        }

        corr.status = CorrectionStatus.APPROVED if approve else CorrectionStatus.REJECTED
        corr.reviewed_by = actor
        corr.reviewed_at = timezone.now()
        corr.review_note = review_note.strip()
        corr.updated_by = actor
        corr.save(
            update_fields=[
                "status",
                "reviewed_by",
                "reviewed_at",
                "review_note",
                "updated_by",
                "updated_at",
            ]
        )

        new_values: dict[str, Any] = {"decision": corr.status, "review_note": corr.review_note}
        if approve:
            att.status = corr.requested_status
            att.payable_units = compute_payable_units(corr.requested_status)
            att.overtime_hours = corr.requested_overtime_hours
            att.approved_by = actor
            att.approved_at = timezone.now()
            att.updated_by = actor
            att.save(
                update_fields=[
                    "status",
                    "payable_units",
                    "overtime_hours",
                    "approved_by",
                    "approved_at",
                    "updated_by",
                    "updated_at",
                ]
            )
            new_values.update(
                {
                    "status": att.status,
                    "payable_units": str(att.payable_units),
                    "overtime_hours": str(att.overtime_hours),
                }
            )

        log_audit_event(
            action=f"attendance.correction_{corr.status}",
            entity_type="attendance_correction",
            entity_id=str(corr.pk),
            actor=actor,
            organization=corr.organization,
            plant=corr.plant,
            previous_values=prev_values,
            new_values=new_values,
            reason=corr.reason,
            request=request,
        )
        if approve:
            from apps.payroll.services import refresh_employee_draft_payroll

            refresh_employee_draft_payroll(
                employee=corr.attendance.employee,
                year=att.attendance_date.year,
                month=att.attendance_date.month,
                actor=actor,
            )
    return corr
