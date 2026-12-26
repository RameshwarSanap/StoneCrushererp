from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    AccountViewSet,
    CashFlowSummaryView,
    CashTransactionViewSet,
    JournalEntryViewSet,
)

router = DefaultRouter()
router.register("finance/accounts", AccountViewSet, basename="finance-account")
router.register("finance/journal-entries", JournalEntryViewSet, basename="finance-journal")
router.register("finance/cash-transactions", CashTransactionViewSet, basename="finance-cash")

urlpatterns = [
    path("finance/cash-flow/", CashFlowSummaryView.as_view(), name="finance-cash-flow"),
    path("", include(router.urls)),
]
