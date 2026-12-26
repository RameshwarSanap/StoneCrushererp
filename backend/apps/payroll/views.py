import io
import zipfile
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import HttpResponse
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet, ReadOnlyModelViewSet

from apps.accounts.permissions import require_permission
from apps.accounts.selectors import get_allowed_plant_ids, scope_queryset_to_user
from apps.employees.models import Employee
from apps.finance.services import IdempotencyConflictError, run_idempotent
from apps.reports.exporters import build_pdf_report, build_xlsx_report
from common.constants import round_money

from .models import (
    AdvanceStatus,
    EmployeeAdvance,
    PaymentBatch,
    PayrollPeriod,
    PayrollRecord,
    PayrollStatus,
    ReportUploadQueue,
    SalaryPayment,
)
from .pdf import render_advance_receipt_pdf, render_salary_slip_pdf
from .serializers import (
    BulkPaymentBatchInputSerializer,
    EmployeeAdvanceSerializer,
    PaymentBatchSerializer,
    PayrollPeriodSerializer,
    PayrollRecordSerializer,
    RecordAdvanceInputSerializer,
    RecordPaymentInputSerializer,
    ReportUploadQueueSerializer,
    SalaryPaymentSerializer,
)
from .services import (
    approve_payroll_record,
    generate_payroll_period,
    get_missing_attendance_report,
    queue_monthly_payroll_drive_bundle,
    record_bulk_payment_batch,
    record_employee_advance,
    record_salary_payment,
    reverse_payroll_record,
    reverse_salary_payment,
)


def _conflict_response(request: Request, message: str) -> Response:
    return Response(
        {
            "error": {
                "code": "idempotency_conflict",
                "message": message,
                "details": {},
                "request_id": getattr(request, "request_id", None),
            }
        },
        status=status.HTTP_409_CONFLICT,
    )


def _payroll_period_rows(period: PayrollPeriod) -> tuple[list[str], list[list[object]]]:
    headers = [
        "Emp Code",
        "Name",
        "Designation",
        "Monthly Salary",
        "Calc Days",
        "Present",
        "Absent",
        "Half Days",
        "Attendance Deduction",
        "Earned Salary",
        "Advance Recovery",
        "Final Payable",
        "Paid",
        "Pending",
        "Status",
    ]
    rows: list[list[object]] = []
    recs = period.records.select_related("employee", "employee__designation_ref").order_by(
        "employee__employee_code"
    )
    for r in recs:
        desig = (
            r.employee.designation_ref.name
            if r.employee.designation_ref_id
            else (r.employee.designation or "")
        )
        rows.append(
            [
                r.employee.employee_code,
                r.employee.full_name,
                desig,
                str(r.rate_snapshot),
                r.policy_days_snapshot,
                str(r.present_days_snapshot),
                str(r.absent_days_snapshot),
                str(r.half_days_snapshot),
                str(r.attendance_deduction),
                str(r.earned_salary or r.gross_earnings),
                str(r.advance_recovery_total),
                str(r.net_payable),
                str(r.paid_amount),
                str(r.pending_amount),
                r.status,
            ]
        )
    return headers, rows


class PayrollPeriodViewSet(ModelViewSet):
    serializer_class = PayrollPeriodSerializer
    filterset_fields = ["plant", "year", "month", "status"]
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        if self.action in ("create", "generate", "finalize_all", "queue_drive_bundle"):
            return [require_permission("payroll.manage")()]
        return [require_permission("payroll.view")()]

    def get_queryset(self):
        qs = PayrollPeriod.objects.select_related("plant")
        return scope_queryset_to_user(qs, self.request.user)  # type: ignore[arg-type]

    def perform_create(self, serializer: PayrollPeriodSerializer) -> None:
        plant = serializer.validated_data["plant"]
        allowed = get_allowed_plant_ids(self.request.user)  # type: ignore[arg-type]
        if plant.pk not in allowed:
            raise ValidationError({"plant": "Plant not authorized."})
        serializer.save(
            organization_id=self.request.user.organization_id,  # type: ignore[union-attr]
            created_by=self.request.user,
            updated_by=self.request.user,
        )

    @action(detail=True, methods=["post"])
    def generate(self, request: Request, pk: str | None = None) -> Response:
        period = self.get_object()
        records = generate_payroll_period(period=period, actor=request.user, request=request)
        return Response(
            {"count": len(records), "results": PayrollRecordSerializer(records, many=True).data}
        )

    @action(detail=True, methods=["get"], url_path="missing-attendance")
    def missing_attendance(self, request: Request, pk: str | None = None) -> Response:
        period = self.get_object()
        return Response(get_missing_attendance_report(period))

    @action(detail=True, methods=["get"])
    def summary(self, request: Request, pk: str | None = None) -> Response:
        period = self.get_object()
        recs = list(period.records.exclude(status=PayrollStatus.REVERSED))
        def _tot(attr: str) -> str:
            return str(round_money(sum((getattr(r, attr) for r in recs), Decimal("0.00"))))

        return Response(
            {
                "period_id": str(period.pk),
                "year": period.year,
                "month": period.month,
                "record_count": len(recs),
                "total_monthly_salary": _tot("rate_snapshot"),
                "total_attendance_deductions": _tot("attendance_deduction"),
                "total_earned_salary": str(
                    round_money(
                        sum(
                            (
                                r.earned_salary if r.earned_salary > 0 else r.gross_earnings
                                for r in recs
                            ),
                            Decimal("0.00"),
                        )
                    )
                ),
                "total_advance_recovery": _tot("advance_recovery_total"),
                "total_final_payable": _tot("net_payable"),
                "total_salary_paid": _tot("paid_amount"),
                "total_pending_salary": str(
                    round_money(sum((r.pending_amount for r in recs), Decimal("0.00")))
                ),
                "missing_attendance_total": sum(r.missing_attendance_days for r in recs),
            }
        )

    @action(detail=True, methods=["get"], url_path="slips.zip")
    def slips_zip(self, request: Request, pk: str | None = None) -> HttpResponse:
        period = self.get_object()
        recs = list(
            period.records.select_related(
                "employee", "employee__designation_ref", "plant", "organization", "payroll_period"
            ).exclude(status=PayrollStatus.REVERSED)
        )
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for rec in recs:
                pdf_bytes = render_salary_slip_pdf(rec)
                fname = f"{rec.employee.employee_code}_{period.year}_{period.month:02d}.pdf"
                zf.writestr(fname, pdf_bytes)
        resp = HttpResponse(buf.getvalue(), content_type="application/zip")
        resp["Content-Disposition"] = (
            f'attachment; filename="salary_slips_{period.year}_{period.month:02d}.zip"'
        )
        return resp

    @action(detail=True, methods=["get"])
    def export(self, request: Request, pk: str | None = None) -> HttpResponse:
        period = self.get_object()
        fmt = request.query_params.get("export_format", "xlsx").lower()
        title = f"Monthly Payroll {period.year}-{period.month:02d}"
        headers, rows = _payroll_period_rows(period)
        if fmt == "pdf":
            blob = build_pdf_report(title=title, headers=headers, rows=rows)
            resp = HttpResponse(blob, content_type="application/pdf")
            resp["Content-Disposition"] = (
                f'attachment; filename="monthly_payroll_{period.year}_{period.month:02d}.pdf"'
            )
            return resp
        blob = build_xlsx_report(title=title, headers=headers, rows=rows)
        resp = HttpResponse(
            blob,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = (
            f'attachment; filename="monthly_payroll_{period.year}_{period.month:02d}.xlsx"'
        )
        return resp

    @action(detail=True, methods=["post"], url_path="queue-drive-bundle")
    def queue_drive_bundle(self, request: Request, pk: str | None = None) -> Response:
        period = self.get_object()
        items = queue_monthly_payroll_drive_bundle(period=period, actor=request.user)
        return Response(
            {
                "queued_count": len(items),
                "note": (
                    "Reports queued locally for retry. Live Google Drive upload requires "
                    "external Google OAuth credentials."
                ),
                "results": ReportUploadQueueSerializer(items, many=True).data,
            },
            status=status.HTTP_201_CREATED,
        )


class PayrollRecordViewSet(ReadOnlyModelViewSet):
    serializer_class = PayrollRecordSerializer
    filterset_fields = ["payroll_period", "plant", "employee", "status"]
    search_fields = ["employee__employee_code", "employee__full_name", "slip_no"]

    def get_permissions(self):
        if self.action == "review":
            return [require_permission("payroll.manage")()]
        if self.action in ("approve", "finalize"):
            return [require_permission("payroll.approve")()]
        if self.action == "reverse":
            return [require_permission("payments.approve")()]
        return [require_permission("payroll.view")()]

    def get_queryset(self):
        qs = PayrollRecord.objects.select_related(
            "employee",
            "employee__designation_ref",
            "plant",
            "payroll_period",
            "organization",
        )
        return scope_queryset_to_user(qs, self.request.user)  # type: ignore[arg-type]

    def get_object(self):
        try:
            return super().get_object()
        except Exception as exc:
            raise NotFound("Payroll record not found.") from exc

    @action(detail=False, methods=["get"], url_path="payable-summary")
    def payable_summary(self, request: Request) -> Response:
        """All-time pending salary totals across authorized plants (to-date payable)."""
        qs = self.get_queryset()
        plant_id = request.query_params.get("plant")
        if plant_id:
            qs = qs.filter(plant_id=plant_id)

        finalized_statuses = [
            PayrollStatus.APPROVED,
            PayrollStatus.FINALIZED,
            PayrollStatus.PARTIALLY_PAID,
            PayrollStatus.PAID,
        ]
        finalized = list(qs.filter(status__in=finalized_statuses))
        drafts = list(qs.filter(status__in=[PayrollStatus.DRAFT, PayrollStatus.UNDER_REVIEW]))

        total_approved_payable = round_money(
            sum((r.net_payable for r in finalized), Decimal("0.00"))
        )
        total_paid = round_money(sum((r.paid_amount for r in finalized), Decimal("0.00")))
        total_pending = round_money(
            sum(
                (r.pending_amount for r in finalized if r.status != PayrollStatus.PAID),
                Decimal("0.00"),
            )
        )
        total_draft_est = round_money(sum((r.net_payable for r in drafts), Decimal("0.00")))

        adv_qs = scope_queryset_to_user(
            EmployeeAdvance.objects.filter(
                status__in=[AdvanceStatus.APPROVED, AdvanceStatus.PARTIALLY_RECOVERED]
            ),
            request.user,  # type: ignore[arg-type]
        )
        if plant_id:
            adv_qs = adv_qs.filter(plant_id=plant_id)
        total_outstanding_adv = round_money(
            sum((a.remaining_amount for a in adv_qs), Decimal("0.00"))
        )

        # Per-employee pending balance to date
        by_employee: dict[str, str] = {}
        for r in finalized:
            if r.pending_amount > 0:
                key = str(r.employee_id)
                cur = Decimal(by_employee.get(key, "0.00"))
                by_employee[key] = str(round_money(cur + r.pending_amount))

        return Response(
            {
                "total_approved_payable": str(total_approved_payable),
                "total_paid_to_date": str(total_paid),
                "total_pending_to_date": str(total_pending),
                "total_draft_estimated": str(total_draft_est),
                "total_outstanding_advances": str(total_outstanding_adv),
                "payable_record_count": sum(1 for r in finalized if r.pending_amount > 0),
                "pending_by_employee": by_employee,
            }
        )

    @action(detail=True, methods=["post"])
    def review(self, request: Request, pk: str | None = None) -> Response:
        record = self.get_object()
        if record.status != PayrollStatus.DRAFT:
            raise ValidationError("Only draft records can be moved to review.")
        record.status = PayrollStatus.UNDER_REVIEW
        record.updated_by = request.user
        record.save(update_fields=["status", "updated_by", "updated_at"])
        return Response(PayrollRecordSerializer(record).data)

    @action(detail=True, methods=["post"])
    def approve(self, request: Request, pk: str | None = None) -> Response:
        record = self.get_object()
        ack = bool(request.data.get("acknowledge_missing_attendance", False))
        try:
            updated = approve_payroll_record(
                record=record,
                actor=request.user,
                finalized_status=PayrollStatus.APPROVED,
                acknowledge_missing_attendance=ack,
                request=request,
            )
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        return Response(PayrollRecordSerializer(updated).data)

    @action(detail=True, methods=["post"])
    def finalize(self, request: Request, pk: str | None = None) -> Response:
        record = self.get_object()
        ack = bool(request.data.get("acknowledge_missing_attendance", False))
        try:
            updated = approve_payroll_record(
                record=record,
                actor=request.user,
                finalized_status=PayrollStatus.FINALIZED,
                acknowledge_missing_attendance=ack,
                request=request,
            )
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        return Response(PayrollRecordSerializer(updated).data)

    @action(detail=True, methods=["post"])
    def reverse(self, request: Request, pk: str | None = None) -> Response:
        record = self.get_object()
        reason = str(request.data.get("reason", "")).strip()
        try:
            updated = reverse_payroll_record(
                record=record, reason=reason, actor=request.user, request=request
            )
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        return Response(PayrollRecordSerializer(updated).data)

    @action(detail=True, methods=["get"], url_path="slip.pdf")
    def slip_pdf(self, request: Request, pk: str | None = None) -> HttpResponse:
        record = self.get_object()
        pdf_bytes = render_salary_slip_pdf(record)
        filename = (
            f"salary_slip_{record.employee.employee_code}"
            f"_{record.payroll_period.year}_{record.payroll_period.month:02d}.pdf"
        )
        response = HttpResponse(pdf_bytes, content_type="application/pdf")
        disposition = "inline" if request.query_params.get("inline") == "1" else "attachment"
        response["Content-Disposition"] = f'{disposition}; filename="{filename}"'
        return response


class EmployeeAdvanceViewSet(ModelViewSet):
    serializer_class = EmployeeAdvanceSerializer
    filterset_fields = ["plant", "employee", "status", "payment_method"]
    search_fields = ["advance_no", "employee__employee_code", "employee__full_name", "reason"]
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        if self.action == "create":
            return [require_permission("payroll.manage")()]
        return [require_permission("payroll.view")()]

    def get_queryset(self):
        qs = EmployeeAdvance.objects.select_related("employee", "plant")
        return scope_queryset_to_user(qs, self.request.user)  # type: ignore[arg-type]

    def create(self, request: Request, *args: object, **kwargs: object) -> Response:
        idemp_key = request.headers.get("Idempotency-Key", "").strip()
        ser = RecordAdvanceInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data

        allowed = get_allowed_plant_ids(request.user)  # type: ignore[arg-type]
        emp = Employee.objects.filter(
            pk=d["employee"],
            organization_id=request.user.organization_id,  # type: ignore[union-attr]
            plant_id__in=allowed,
        ).first()
        if emp is None:
            raise NotFound("Employee not found.")

        def _op() -> tuple[int, dict[str, object]]:
            adv = record_employee_advance(
                employee=emp,
                advance_date=d["advance_date"],
                amount=d["amount"],
                payment_method=d["payment_method"],
                reference_no=d.get("reference_no", ""),
                reason=d.get("reason", ""),
                idempotency_key=idemp_key,
                actor=request.user,
                request=request,
            )
            return status.HTTP_201_CREATED, dict(EmployeeAdvanceSerializer(adv).data)

        if idemp_key:
            try:
                code, body, replayed = run_idempotent(
                    organization=request.user.organization,  # type: ignore[arg-type]
                    scope="employee_advance",
                    key=idemp_key,
                    payload=request.data,
                    operation=_op,
                )
            except IdempotencyConflictError as exc:
                return _conflict_response(request, str(exc))
            except DjangoValidationError as exc:
                raise ValidationError(exc.messages) from exc
            resp = Response(body, status=code)
            resp["X-Idempotent-Replay"] = "true" if replayed else "false"
            return resp

        try:
            code, body = _op()
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        return Response(body, status=code)

    @action(detail=False, methods=["get"])
    def summary(self, request: Request) -> Response:
        qs = self.get_queryset().exclude(status=AdvanceStatus.CANCELLED)
        plant_id = request.query_params.get("plant")
        if plant_id:
            qs = qs.filter(plant_id=plant_id)
        rows = list(qs)
        total_paid = round_money(sum((a.amount for a in rows), Decimal("0.00")))
        total_rec = round_money(sum((a.recovered_amount for a in rows), Decimal("0.00")))
        return Response(
            {
                "count": len(rows),
                "total_advance_paid": str(total_paid),
                "total_advance_recovered": str(total_rec),
                "outstanding_advance_balance": str(round_money(total_paid - total_rec)),
            }
        )

    @action(detail=True, methods=["get"], url_path="receipt.pdf")
    def receipt_pdf(self, request: Request, pk: str | None = None) -> HttpResponse:
        adv = self.get_object()
        blob = render_advance_receipt_pdf(adv)
        resp = HttpResponse(blob, content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="advance_{adv.advance_no}.pdf"'
        return resp

    @action(detail=False, methods=["get"])
    def export(self, request: Request) -> HttpResponse:
        fmt = request.query_params.get("export_format", "xlsx").lower()
        qs = self.get_queryset()[:2000]
        headers = [
            "Advance No",
            "Date",
            "Emp Code",
            "Name",
            "Amount",
            "Recovered",
            "Outstanding",
            "Method",
            "Ref",
            "Reason",
            "Status",
        ]
        rows = [
            [
                a.advance_no,
                str(a.advance_date),
                a.employee.employee_code,
                a.employee.full_name,
                str(a.amount),
                str(a.recovered_amount),
                str(a.remaining_amount),
                a.payment_method,
                a.reference_no,
                a.reason,
                a.recovery_status,
            ]
            for a in qs
        ]
        if fmt == "pdf":
            blob = build_pdf_report(title="Salary Advances Report", headers=headers, rows=rows)
            resp = HttpResponse(blob, content_type="application/pdf")
            resp["Content-Disposition"] = 'attachment; filename="salary_advances.pdf"'
            return resp
        blob = build_xlsx_report(title="Salary Advances Report", headers=headers, rows=rows)
        resp = HttpResponse(
            blob,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = 'attachment; filename="salary_advances.xlsx"'
        return resp


class SalaryPaymentViewSet(ModelViewSet):
    serializer_class = SalaryPaymentSerializer
    filterset_fields = ["plant", "employee", "status", "payment_method"]
    search_fields = ["employee__employee_code", "employee__full_name", "reference_no"]
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        if self.action == "reverse":
            return [require_permission("payments.approve")()]
        if self.action == "create":
            return [require_permission("payments.record")()]
        return [require_permission("payroll.view")()]

    def get_queryset(self):
        qs = SalaryPayment.objects.select_related("employee", "plant")
        return scope_queryset_to_user(qs, self.request.user)  # type: ignore[arg-type]

    def create(self, request: Request, *args: object, **kwargs: object) -> Response:
        idemp_key = request.headers.get("Idempotency-Key", "").strip()
        if not idemp_key:
            raise ValidationError("Idempotency-Key header is required.")

        serializer = RecordPaymentInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        allowed = get_allowed_plant_ids(request.user)  # type: ignore[arg-type]
        rec = PayrollRecord.objects.filter(
            pk=data["payroll_record_id"],
            organization_id=request.user.organization_id,  # type: ignore[union-attr]
            plant_id__in=allowed,
        ).first()
        if rec is None:
            raise NotFound("Payroll record not found.")

        def _op() -> tuple[int, dict[str, object]]:
            payment = record_salary_payment(
                payroll_record=rec,
                amount=data["amount"],
                payment_date=data["payment_date"],
                payment_method=data["payment_method"],
                reference_no=data["reference_no"],
                notes=data.get("notes", ""),
                idempotency_key=idemp_key,
                actor=request.user,
                request=request,
            )
            return status.HTTP_201_CREATED, dict(SalaryPaymentSerializer(payment).data)

        try:
            code, body, replayed = run_idempotent(
                organization=request.user.organization,  # type: ignore[arg-type]
                scope="salary_payment",
                key=idemp_key,
                payload=request.data,
                operation=_op,
            )
        except IdempotencyConflictError as exc:
            return _conflict_response(request, str(exc))
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc

        resp = Response(body, status=code)
        resp["X-Idempotent-Replay"] = "true" if replayed else "false"
        return resp

    @action(detail=True, methods=["post"])
    def reverse(self, request: Request, pk: str | None = None) -> Response:
        payment = self.get_object()
        reason = str(request.data.get("reason", "")).strip()
        try:
            reversed_pay = reverse_salary_payment(
                payment=payment, reason=reason, actor=request.user, request=request
            )
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        return Response(SalaryPaymentSerializer(reversed_pay).data)


class PaymentBatchViewSet(ModelViewSet):
    serializer_class = PaymentBatchSerializer
    filterset_fields = ["plant", "payroll_period", "status"]
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        if self.action in ("create", "preview"):
            return [require_permission("payments.record")()]
        return [require_permission("payroll.view")()]

    def get_queryset(self):
        qs = PaymentBatch.objects.select_related("plant", "payroll_period")
        return scope_queryset_to_user(qs, self.request.user)  # type: ignore[arg-type]

    @action(detail=False, methods=["post"])
    def preview(self, request: Request) -> Response:
        serializer = BulkPaymentBatchInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        items = serializer.validated_data["items"]
        total = round_money(sum((Decimal(i["amount"]) for i in items), Decimal("0.00")))
        return Response({"item_count": len(items), "total_amount": str(total)})

    def create(self, request: Request, *args: object, **kwargs: object) -> Response:
        idemp_key = request.headers.get("Idempotency-Key", "").strip()
        if not idemp_key:
            raise ValidationError("Idempotency-Key header is required.")

        serializer = BulkPaymentBatchInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        allowed = get_allowed_plant_ids(request.user)  # type: ignore[arg-type]
        period = PayrollPeriod.objects.filter(
            pk=data["payroll_period_id"],
            organization_id=request.user.organization_id,  # type: ignore[union-attr]
            plant_id__in=allowed,
        ).first()
        if period is None:
            raise NotFound("Payroll period not found.")

        def _op() -> tuple[int, dict[str, object]]:
            batch = record_bulk_payment_batch(
                period=period,
                items=data["items"],
                payment_date=data["payment_date"],
                payment_method=data["payment_method"],
                reference_no=data["reference_no"],
                idempotency_key=idemp_key,
                notes=data["notes"],
                actor=request.user,
                request=request,
            )
            return status.HTTP_201_CREATED, dict(PaymentBatchSerializer(batch).data)

        try:
            code, body, replayed = run_idempotent(
                organization=request.user.organization,  # type: ignore[arg-type]
                scope="payment_batch",
                key=idemp_key,
                payload=request.data,
                operation=_op,
            )
        except IdempotencyConflictError as exc:
            return _conflict_response(request, str(exc))
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc

        resp = Response(body, status=code)
        resp["X-Idempotent-Replay"] = "true" if replayed else "false"
        return resp


class ReportUploadQueueViewSet(ReadOnlyModelViewSet):
    serializer_class = ReportUploadQueueSerializer
    filterset_fields = ["plant", "status", "category", "reference_period"]

    def get_permissions(self):
        return [require_permission("payroll.view")()]

    def get_queryset(self):
        return scope_queryset_to_user(
            ReportUploadQueue.objects.all(), self.request.user  # type: ignore[arg-type]
        )
