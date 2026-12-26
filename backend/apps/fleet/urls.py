from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import DriverAssignmentViewSet, DriverViewSet, VehicleTripViewSet, VehicleViewSet

router = DefaultRouter()
router.register("vehicles", VehicleViewSet, basename="vehicle")
router.register("drivers", DriverViewSet, basename="driver")
router.register("driver-assignments", DriverAssignmentViewSet, basename="driver-assignment")
router.register("trips", VehicleTripViewSet, basename="vehicle-trip")

urlpatterns = [path("", include(router.urls))]
