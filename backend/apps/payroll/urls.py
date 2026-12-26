from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    EmployeeAdvanceViewSet,
    PaymentBatchViewSet,
    PayrollPeriodViewSet,
    PayrollRecordViewSet,
    ReportUploadQueueViewSet,
    SalaryPaymentViewSet,
)

router = DefaultRouter()
router.register("payroll/periods", PayrollPeriodViewSet, basename="payroll-period")
router.register("payroll/records", PayrollRecordViewSet, basename="payroll-record")
router.register("payroll/advances", EmployeeAdvanceViewSet, basename="payroll-advance")
router.register("payroll/payments", SalaryPaymentViewSet, basename="payroll-payment")
router.register("payroll/payment-batches", PaymentBatchViewSet, basename="payroll-batch")
router.register("payroll/report-queue", ReportUploadQueueViewSet, basename="payroll-report-queue")

urlpatterns = [path("", include(router.urls))]
