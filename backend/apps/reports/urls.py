from django.urls import path

from .views import (
    DashboardSummaryView,
    ReportCatalogView,
    ReportExportView,
    ReportPreviewView,
)

urlpatterns = [
    path("dashboard/summary/", DashboardSummaryView.as_view(), name="dashboard-summary"),
    path("reports/", ReportCatalogView.as_view(), name="report-catalog"),
    path("reports/<str:report_type>/", ReportPreviewView.as_view(), name="report-preview"),
    path(
        "reports/<str:report_type>/export/",
        ReportExportView.as_view(),
        name="report-export",
    ),
]
