import calendar
from datetime import date

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError
from django.http import HttpResponse
from django_filters import rest_framework as filters
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from apps.accounts.permissions import require_permission
from apps.accounts.selectors import get_allowed_plant_ids, scope_queryset_to_user
from apps.audit.services import log_audit_event
from apps.employees.models import Employee
from apps.organizations.models import Plant
from apps.reports.exporters import build_pdf_report, build_xlsx_report

from .models import Attendance, AttendanceCorrectionRequest
from .serializers import (
    AttendanceCorrectionSerializer,
    AttendanceSerializer,
    BulkAttendanceSerializer,
)
from .services import (
    compute_payable_units,
    mark_bulk_attendance,
    mark_single_attendance,
    review_correction_request,
    validate_attendance_date,
)


class AttendanceFilter(filters.FilterSet):
    date_from = filters.DateFilter(field_name="attendance_date", lookup_expr="gte")
    date_to = filters.DateFilter(field_name="attendance_date", lookup_expr="lte")

    class Meta:
        model = Attendance
        fields = ["plant", "employee", "status", "is_locked", "date_from", "date_to"]


class AttendanceViewSet(ModelViewSet):
    serializer_class = AttendanceSerializer
    filterset_class = AttendanceFilter
    search_fields = ["employee__employee_code", "employee__full_name", "notes"]
    ordering_fields = ["attendance_date", "status", "overtime_hours"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_permissions(self):
        if self.action in ("create", "partial_update", "bulk"):
            return [require_permission("attendance.record")()]
        return [require_permission("attendance.view")()]

    def get_queryset(self):
        qs = Attendance.objects.select_related("employee", "employee__designation_ref", "plant")
        return scope_queryset_to_user(qs, self.request.user)  # type: ignore[arg-type]

    def get_object(self):
        try:
            return super().get_object()
        except Exception as exc:
            raise NotFound("Attendance record not found.") from exc

    def create(self, request: Request, *args: object, **kwargs: object) -> Response:
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        emp = serializer.validated_data["employee"]
        allowed = get_allowed_plant_ids(request.user)  # type: ignore[arg-type]
        if emp.organization_id != request.user.organization_id or emp.plant_id not in allowed:  # type: ignore[union-attr]
            raise NotFound("Employee not found.")
        try:
            record = mark_single_attendance(
                employee=emp,
                attendance_date=serializer.validated_data["attendance_date"],
                status_code=serializer.validated_data["status"],
                overtime_hours=serializer.validated_data.get("overtime_hours", 0),
                notes=serializer.validated_data.get("notes", ""),
                actor=request.user,
                request=request,
            )
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        except IntegrityError:
            return Response(
                {
                    "error": {
                        "code": "duplicate_attendance",
                        "message": "Attendance already exists for this employee and date.",
                        "details": {},
                        "request_id": getattr(request, "request_id", None),
                    }
                },
                status=status.HTTP_409_CONFLICT,
            )
        return Response(AttendanceSerializer(record).data, status=status.HTTP_201_CREATED)

    def perform_update(self, serializer: AttendanceSerializer) -> None:
        instance = serializer.instance
        if instance.is_locked:
            raise ValidationError(
                "Locked attendance cannot be edited directly. Submit a correction request."
            )
        new_date = serializer.validated_data.get("attendance_date", instance.attendance_date)
        try:
            validate_attendance_date(plant=instance.plant, target_date=new_date)
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        new_status = serializer.validated_data.get("status", instance.status)
        payable = compute_payable_units(new_status)
        updated = serializer.save(payable_units=payable, updated_by=self.request.user)
        log_audit_event(
            action="attendance.updated",
            entity_type="attendance",
            entity_id=str(updated.pk),
            actor=self.request.user,
            organization=updated.organization,
            plant=updated.plant,
            new_values={"status": updated.status, "overtime_hours": str(updated.overtime_hours)},
            request=self.request,
        )
        from apps.payroll.services import refresh_employee_draft_payroll

        refresh_employee_draft_payroll(
            employee=updated.employee,
            year=updated.attendance_date.year,
            month=updated.attendance_date.month,
            actor=self.request.user,
        )

    @action(detail=False, methods=["post"])
    def bulk(self, request: Request) -> Response:
        serializer = BulkAttendanceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        plant_id = serializer.validated_data["plant"]
        allowed = get_allowed_plant_ids(request.user)  # type: ignore[arg-type]
        if plant_id not in allowed:
            raise NotFound("Plant not found.")
        plant = Plant.objects.get(pk=plant_id, organization_id=request.user.organization_id)  # type: ignore[union-attr]
        try:
            records = mark_bulk_attendance(
                plant=plant,
                attendance_date=serializer.validated_data["attendance_date"],
                entries=serializer.validated_data["entries"],
                actor=request.user,
                request=request,
            )
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        return Response(
            {"count": len(records), "results": AttendanceSerializer(records, many=True).data},
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["get"])
    def calendar(self, request: Request) -> Response:
        plant_id = request.query_params.get("plant")
        try:
            year = int(request.query_params.get("year", date.today().year))
            month = int(request.query_params.get("month", date.today().month))
            if not (1 <= month <= 12):
                raise ValueError
        except ValueError as exc:
            raise ValidationError("Invalid year or month parameter.") from exc

        last_day = calendar.monthrange(year, month)[1]
        start_date = date(year, month, 1)
        end_date = date(year, month, last_day)

        emp_qs = scope_queryset_to_user(
            Employee.objects.filter(is_active=True), request.user  # type: ignore[arg-type]
        )
        att_qs = scope_queryset_to_user(
            Attendance.objects.filter(
                attendance_date__gte=start_date, attendance_date__lte=end_date
            ),
            request.user,  # type: ignore[arg-type]
        )
        if plant_id:
            emp_qs = emp_qs.filter(plant_id=plant_id)
            att_qs = att_qs.filter(plant_id=plant_id)

        matrix: dict[str, dict[str, str]] = {}
        for rec in att_qs:
            matrix.setdefault(str(rec.employee_id), {})[str(rec.attendance_date.day)] = rec.status

        rows = [
            {
                "employee_id": str(e.pk),
                "employee_code": e.employee_code,
                "full_name": e.full_name,
                "days": matrix.get(str(e.pk), {}),
            }
            for e in emp_qs.order_by("employee_code")[:200]
        ]
        return Response({"year": year, "month": month, "days_in_month": last_day, "rows": rows})

    @action(detail=False, methods=["get"])
    def export(self, request: Request) -> HttpResponse:
        """Download all saved attendance (or filtered range/month) as Excel or PDF."""
        fmt = request.query_params.get("export_format", "xlsx").lower()
        if fmt not in ("xlsx", "pdf"):
            raise ValidationError("Supported formats are 'xlsx' and 'pdf'.")

        qs = self.filter_queryset(self.get_queryset()).order_by(
            "-attendance_date", "employee__employee_code"
        )[:5000]
        date_from = request.query_params.get("date_from", "")
        date_to = request.query_params.get("date_to", "")
        suffix = f"_{date_from}_to_{date_to}" if (date_from and date_to) else "_all"
        title = (
            f"Attendance Report ({date_from} to {date_to})"
            if (date_from and date_to)
            else "Attendance Report (All Saved)"
        )
        headers = [
            "Date",
            "Plant",
            "Emp ID",
            "Employee Name",
            "Designation",
            "Status",
            "Payable Units",
            "Notes",
            "Locked",
        ]
        rows = [
            [
                str(r.attendance_date),
                r.plant.code,
                r.employee.employee_code,
                r.employee.full_name,
                (
                    r.employee.designation_ref.name
                    if r.employee.designation_ref_id
                    else (r.employee.designation or "")
                ),
                r.status.replace("_", " ").title(),
                str(r.payable_units),
                r.notes,
                "Yes" if r.is_locked else "No",
            ]
            for r in qs
        ]
        log_audit_event(
            action="attendance.exported",
            entity_type="attendance",
            entity_id=suffix.lstrip("_"),
            actor=request.user,
            organization=request.user.organization,  # type: ignore[union-attr]
            new_values={"format": fmt, "row_count": len(rows)},
            request=request,
        )
        if fmt == "pdf":
            blob = build_pdf_report(title=title, headers=headers, rows=rows)
            resp = HttpResponse(blob, content_type="application/pdf")
            resp["Content-Disposition"] = f'attachment; filename="attendance{suffix}.pdf"'
            return resp
        blob = build_xlsx_report(title=title, headers=headers, rows=rows)
        resp = HttpResponse(
            blob,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = f'attachment; filename="attendance{suffix}.xlsx"'
        return resp


class AttendanceCorrectionViewSet(ModelViewSet):
    serializer_class = AttendanceCorrectionSerializer
    filterset_fields = ["plant", "status"]
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        if self.action in ("approve", "reject"):
            return [require_permission("attendance.approve")()]
        if self.action == "create":
            return [require_permission("attendance.record")()]
        return [require_permission("attendance.view")()]

    def get_queryset(self):
        qs = AttendanceCorrectionRequest.objects.select_related(
            "attendance", "attendance__employee", "requested_by", "plant"
        )
        return scope_queryset_to_user(qs, self.request.user)  # type: ignore[arg-type]

    def perform_create(self, serializer: AttendanceCorrectionSerializer) -> None:
        att = serializer.validated_data["attendance"]
        allowed = get_allowed_plant_ids(self.request.user)  # type: ignore[arg-type]
        if att.organization_id != self.request.user.organization_id or att.plant_id not in allowed:  # type: ignore[union-attr]
            raise NotFound("Attendance record not found.")
        corr = serializer.save(
            organization=att.organization,
            plant=att.plant,
            requested_by=self.request.user,
            created_by=self.request.user,
            updated_by=self.request.user,
        )
        log_audit_event(
            action="attendance.correction_requested",
            entity_type="attendance_correction",
            entity_id=str(corr.pk),
            actor=self.request.user,
            organization=corr.organization,
            plant=corr.plant,
            reason=corr.reason,
            request=self.request,
        )

    def _decide(self, request: Request, approve: bool) -> Response:
        corr = self.get_object()
        note = str(request.data.get("review_note", ""))
        try:
            updated = review_correction_request(
                correction=corr,
                approve=approve,
                actor=request.user,
                review_note=note,
                request=request,
            )
        except DjangoPermissionDenied as exc:
            raise PermissionDenied(str(exc)) from exc
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        return Response(AttendanceCorrectionSerializer(updated).data)

    @action(detail=True, methods=["post"])
    def approve(self, request: Request, pk: str | None = None) -> Response:
        return self._decide(request, approve=True)

    @action(detail=True, methods=["post"])
    def reject(self, request: Request, pk: str | None = None) -> Response:
        return self._decide(request, approve=False)
