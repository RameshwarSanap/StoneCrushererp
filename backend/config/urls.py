"""Root URL configuration for StoneCrusher ERP."""
from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from common.health import liveness_view, readiness_view
from common.views import api_root_view

urlpatterns = [
    path("health/live", liveness_view, name="health-live"),
    path("health/ready", readiness_view, name="health-ready"),
    path("api/v1/", api_root_view, name="api-v1-root"),
    path("api/v1/", include("apps.accounts.urls")),
    path("api/v1/", include("apps.organizations.urls")),
    path("api/v1/", include("apps.employees.urls")),
    path("api/v1/", include("apps.attendance.urls")),
    path("api/v1/", include("apps.finance.urls")),
    path("api/v1/", include("apps.payroll.urls")),
    path("api/v1/", include("apps.fleet.urls")),
    path("api/v1/", include("apps.fuel.urls")),
    path("api/v1/", include("apps.inventory.urls")),
    path("api/v1/", include("apps.production.urls")),
    path("api/v1/", include("apps.sales.urls")),
    path("api/v1/", include("apps.maintenance.urls")),
    path("api/v1/", include("apps.notifications.urls")),
    path("api/v1/", include("apps.reports.urls")),
    path("api/v1/", include("apps.audit.urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("admin/", admin.site.urls),
]

# Expose interactive Swagger UI only when DEBUG is explicitly enabled.
if settings.DEBUG:
    urlpatterns.append(
        path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui")
    )
