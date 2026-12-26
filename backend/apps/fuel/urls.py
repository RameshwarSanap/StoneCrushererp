from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import FuelTankViewSet, FuelTransactionViewSet

router = DefaultRouter()
router.register("fuel/tanks", FuelTankViewSet, basename="fuel-tank")
router.register("fuel/transactions", FuelTransactionViewSet, basename="fuel-txn")

urlpatterns = [path("", include(router.urls))]
