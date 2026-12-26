from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import AttendanceCorrectionViewSet, AttendanceViewSet

router = DefaultRouter()
router.register("attendance/corrections", AttendanceCorrectionViewSet, basename="attendance-corr")
router.register("attendance", AttendanceViewSet, basename="attendance")

urlpatterns = [path("", include(router.urls))]
