from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    MaterialViewSet,
    StockAdjustmentViewSet,
    StockBalanceViewSet,
    StockMovementViewSet,
    StorageLocationViewSet,
)

router = DefaultRouter()
router.register("materials", MaterialViewSet, basename="material")
router.register("storage-locations", StorageLocationViewSet, basename="storage-location")
router.register("inventory/balances", StockBalanceViewSet, basename="stock-balance")
router.register("inventory/movements", StockMovementViewSet, basename="stock-movement")
router.register("inventory/adjustments", StockAdjustmentViewSet, basename="stock-adjustment")

urlpatterns = [path("", include(router.urls))]
