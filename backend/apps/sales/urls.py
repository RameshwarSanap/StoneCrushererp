from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    CustomerPaymentViewSet,
    CustomerViewSet,
    DispatchViewSet,
    InvoiceViewSet,
    SupplierPaymentViewSet,
    SupplierViewSet,
)

router = DefaultRouter()
router.register("customers", CustomerViewSet, basename="customer")
router.register("suppliers", SupplierViewSet, basename="supplier")
router.register("dispatches", DispatchViewSet, basename="dispatch")
router.register("invoices", InvoiceViewSet, basename="invoice")
router.register("customer-payments", CustomerPaymentViewSet, basename="customer-payment")
router.register("supplier-payments", SupplierPaymentViewSet, basename="supplier-payment")

urlpatterns = [path("", include(router.urls))]
