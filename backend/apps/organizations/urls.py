from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import OrganizationSettingsView, PlantViewSet

router = DefaultRouter()
router.register("plants", PlantViewSet, basename="plant")

urlpatterns = [
    path("organization/settings/", OrganizationSettingsView.as_view(), name="org-settings"),
    path("", include(router.urls)),
]
