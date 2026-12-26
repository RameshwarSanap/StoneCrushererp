import uuid
from datetime import date

from django.http import HttpResponse
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from apps.accounts.permissions import IsActiveOrgUser
from apps.accounts.selectors import get_allowed_plant_ids, user_has_permission
from apps.audit.services import log_audit_event

from .catalog import REPORT_CATALOG, generate_report_table
from .dashboard import compute_dashboard_summary
from .exporters import build_pdf_report, build_xlsx_report


class ExportRateThrottle(UserRateThrottle):
    scope = "export"


def _resolve_plants(request: Request) -> set[uuid.UUID]:
    allowed = get_allowed_plant_ids(request.user)  # type: ignore[arg-type]
    plant_param = request.query_params.get("plant")
    if plant_param:
        try:
            pid = uuid.UUID(plant_param)
        except ValueError as exc:
            raise ValidationError("Invalid plant UUID.") from exc
        if pid not in allowed:
            raise NotFound("Plant not found.")
        return {pid}
    return allowed


def _parse_date(val: str | None) -> date | None:
    if not val:
        return None
    try:
        return date.fromisoformat(val)
    except ValueError as exc:
        raise ValidationError(f"Invalid date format: {val}") from exc


class DashboardSummaryView(APIView):
    permission_classes = [IsActiveOrgUser]

    def get(self, request: Request) -> Response:
        plants = _resolve_plants(request)
        if not plants:
            raise PermissionDenied("No plants assigned to this user.")
        include_finance = user_has_permission(request.user, "dashboard.finance")  # type: ignore[arg-type]
        data = compute_dashboard_summary(
            organization_id=request.user.organization_id,  # type: ignore[union-attr]
            plant_ids=plants,
            date_from=_parse_date(request.query_params.get("date_from")),
            date_to=_parse_date(request.query_params.get("date_to")),
            include_finance=include_finance,
        )
        return Response(data)


class ReportCatalogView(APIView):
    permission_classes = [IsActiveOrgUser]

    def get(self, request: Request) -> Response:
        items = [
            {"key": key, "title": title, "permission": perm}
            for key, (title, perm) in REPORT_CATALOG.items()
            if user_has_permission(request.user, perm)  # type: ignore[arg-type]
        ]
        return Response({"results": items})


class ReportPreviewView(APIView):
    permission_classes = [IsActiveOrgUser]

    def get(self, request: Request, report_type: str) -> Response:
        if report_type not in REPORT_CATALOG:
            raise NotFound("Report type not found.")
        _, perm = REPORT_CATALOG[report_type]
        if not user_has_permission(request.user, perm):  # type: ignore[arg-type]
            raise PermissionDenied(f"Permission '{perm}' required for this report.")
        plants = _resolve_plants(request)
        title, headers, rows = generate_report_table(
            report_type=report_type,
            organization_id=request.user.organization_id,  # type: ignore[union-attr]
            plant_ids=plants,
            date_from=_parse_date(request.query_params.get("date_from")),
            date_to=_parse_date(request.query_params.get("date_to")),
        )
        return Response({"key": report_type, "title": title, "headers": headers, "rows": rows})


class ReportExportView(APIView):
    permission_classes = [IsActiveOrgUser]
    throttle_classes = [ExportRateThrottle]

    def post(self, request: Request, report_type: str) -> HttpResponse:
        if report_type not in REPORT_CATALOG:
            raise NotFound("Report type not found.")
        _, perm = REPORT_CATALOG[report_type]
        if not user_has_permission(request.user, perm):  # type: ignore[arg-type]
            raise PermissionDenied(f"Permission '{perm}' required to export this report.")

        fmt = (
            request.query_params.get("export_format")
            or request.data.get("export_format")
            or request.data.get("format")
            or "xlsx"
        ).lower()
        if fmt not in ("xlsx", "pdf"):
            raise ValidationError("Supported export formats are 'xlsx' and 'pdf'.")

        plants = _resolve_plants(request)
        title, headers, rows = generate_report_table(
            report_type=report_type,
            organization_id=request.user.organization_id,  # type: ignore[union-attr]
            plant_ids=plants,
            date_from=_parse_date(request.query_params.get("date_from")),
            date_to=_parse_date(request.query_params.get("date_to")),
        )

        log_audit_event(
            action="report.exported",
            entity_type="report",
            entity_id=report_type,
            actor=request.user,
            organization=request.user.organization,  # type: ignore[union-attr]
            new_values={"format": fmt, "row_count": len(rows)},
            request=request,
        )

        if fmt == "pdf":
            blob = build_pdf_report(title=title, headers=headers, rows=rows)
            resp = HttpResponse(blob, content_type="application/pdf")
            resp["Content-Disposition"] = f'attachment; filename="{report_type}.pdf"'
            return resp

        blob = build_xlsx_report(title=title, headers=headers, rows=rows)
        resp = HttpResponse(
            blob,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = f'attachment; filename="{report_type}.xlsx"'
        return resp
