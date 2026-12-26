from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import DesignationViewSet, DriverProfileViewSet, EmployeeViewSet

router = DefaultRouter()
router.register("designations", DesignationViewSet, basename="designation")
router.register("driver-profiles", DriverProfileViewSet, basename="driver-profile")
router.register("employees", EmployeeViewSet, basename="employee")

urlpatterns = [path("", include(router.urls))]
