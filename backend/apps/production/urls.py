from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import ProductionRecordViewSet, ProductionShiftViewSet

router = DefaultRouter()
router.register("production/shifts", ProductionShiftViewSet, basename="prod-shift")
router.register("production/records", ProductionRecordViewSet, basename="prod-record")

urlpatterns = [path("", include(router.urls))]
