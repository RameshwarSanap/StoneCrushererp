"""Customers, Suppliers, Sales Orders, Weighbridge Dispatch, Invoices & Party Payments."""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from apps.fleet.models import Driver, Vehicle
from apps.inventory.models import Material, StorageLocation
from apps.organizations.models import PlantScopedModel
from common.constants import (
    MONEY_DECIMAL_PLACES,
    MONEY_MAX_DIGITS,
    QTY_DECIMAL_PLACES,
    QTY_MAX_DIGITS,
)
from common.models import SoftDeactivatableModel, TimestampedModel, UUIDModel


class Customer(UUIDModel, TimestampedModel, SoftDeactivatableModel):
    organization = models.ForeignKey(
        "organizations.Organization", on_delete=models.PROTECT, related_name="customers"
    )
    code = models.CharField(max_length=32)
    name = models.CharField(max_length=160, db_index=True)
    mobile_number = models.CharField(max_length=20, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    address = models.TextField(blank=True, default="")
    gstin = models.CharField(max_length=20, blank=True, default="")
    opening_balance = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES, default=Decimal("0.00")
    )

    class Meta:
        db_table = "customers"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "code"], name="uniq_cust_org_code"),
            models.CheckConstraint(condition=Q(opening_balance__gte=0), name="cust_open_non_neg"),
        ]

    def __str__(self) -> str:
        return f"{self.code} — {self.name}"


class Supplier(UUIDModel, TimestampedModel, SoftDeactivatableModel):
    organization = models.ForeignKey(
        "organizations.Organization", on_delete=models.PROTECT, related_name="suppliers"
    )
    code = models.CharField(max_length=32)
    name = models.CharField(max_length=160, db_index=True)
    mobile_number = models.CharField(max_length=20, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    address = models.TextField(blank=True, default="")
    gstin = models.CharField(max_length=20, blank=True, default="")
    opening_balance = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES, default=Decimal("0.00")
    )

    class Meta:
        db_table = "suppliers"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "code"], name="uniq_supp_org_code"),
            models.CheckConstraint(condition=Q(opening_balance__gte=0), name="supp_open_non_neg"),
        ]

    def __str__(self) -> str:
        return f"{self.code} — {self.name}"


class SalesOrder(PlantScopedModel):
    order_no = models.CharField(max_length=48)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="sales_orders")
    order_date = models.DateField(db_index=True)
    status = models.CharField(max_length=24, default="confirmed")
    notes = models.TextField(blank=True, default="")

    class Meta:
        db_table = "sales_orders"
        ordering = ["-order_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "order_no"], name="uniq_so_org_no"),
        ]


class DispatchStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    APPROVED = "approved", "Approved"
    REVERSED = "reversed", "Reversed"


class Dispatch(PlantScopedModel):
    """Manual weighbridge dispatch record (AC-14: gross > tare, net = gross - tare)."""

    dispatch_no = models.CharField(max_length=48)
    sales_order = models.ForeignKey(
        SalesOrder, on_delete=models.PROTECT, null=True, blank=True, related_name="dispatches"
    )
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="dispatches")
    material = models.ForeignKey(Material, on_delete=models.PROTECT, related_name="dispatches")
    storage_location = models.ForeignKey(
        StorageLocation, on_delete=models.PROTECT, related_name="dispatches"
    )
    vehicle = models.ForeignKey(
        Vehicle, on_delete=models.PROTECT, null=True, blank=True, related_name="dispatches"
    )
    driver = models.ForeignKey(
        Driver, on_delete=models.PROTECT, null=True, blank=True, related_name="dispatches"
    )
    dispatch_date = models.DateField(db_index=True)
    delivery_location = models.CharField(max_length=160, blank=True, default="")
    gross_weight_mt = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES
    )
    tare_weight_mt = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES
    )
    net_weight_mt = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES
    )
    status = models.CharField(
        max_length=16, choices=DispatchStatus.choices, default=DispatchStatus.DRAFT, db_index=True
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "dispatches"
        ordering = ["-dispatch_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "dispatch_no"], name="uniq_dsp_org_no"
            ),
            models.CheckConstraint(
                condition=Q(gross_weight_mt__gt=F("tare_weight_mt")),
                name="dsp_gross_gt_tare",
            ),
            models.CheckConstraint(condition=Q(net_weight_mt__gt=0), name="dsp_net_pos"),
        ]


class InvoiceStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    ISSUED = "issued", "Issued"
    PARTIALLY_PAID = "partially_paid", "Partially Paid"
    PAID = "paid", "Paid"
    REVERSED = "reversed", "Reversed"


class Invoice(PlantScopedModel):
    invoice_no = models.CharField(max_length=48)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="invoices")
    sales_order = models.ForeignKey(
        SalesOrder, on_delete=models.PROTECT, null=True, blank=True, related_name="invoices"
    )
    dispatch = models.ForeignKey(
        Dispatch, on_delete=models.PROTECT, null=True, blank=True, related_name="invoices"
    )
    invoice_date = models.DateField(db_index=True)
    due_date = models.DateField(null=True, blank=True)
    subtotal = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES
    )
    discount_total = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES, default=Decimal("0.00")
    )
    tax_rate_pct = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal("0.00")
    )
    tax_total = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES, default=Decimal("0.00")
    )
    total_amount = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES
    )
    paid_amount = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES, default=Decimal("0.00")
    )
    status = models.CharField(
        max_length=20, choices=InvoiceStatus.choices, default=InvoiceStatus.DRAFT, db_index=True
    )
    notes = models.TextField(blank=True, default="")

    class Meta:
        db_table = "invoices"
        ordering = ["-invoice_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "invoice_no"], name="uniq_inv_org_no"
            ),
            models.CheckConstraint(condition=Q(total_amount__gte=0), name="inv_total_non_neg"),
            models.CheckConstraint(
                condition=Q(paid_amount__gte=0) & Q(paid_amount__lte=F("total_amount")),
                name="inv_paid_valid",
            ),
        ]

    @property
    def outstanding_amount(self) -> Decimal:
        return self.total_amount - self.paid_amount


class CustomerPayment(PlantScopedModel):
    payment_no = models.CharField(max_length=48)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="payments")
    invoice = models.ForeignKey(
        Invoice, on_delete=models.PROTECT, null=True, blank=True, related_name="payments"
    )
    payment_date = models.DateField(db_index=True)
    amount = models.DecimalField(max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES)
    payment_method = models.CharField(max_length=20, default="bank_transfer")
    reference_no = models.CharField(max_length=100, blank=True, default="")
    idempotency_key = models.CharField(max_length=128)

    class Meta:
        db_table = "customer_payments"
        ordering = ["-payment_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "idempotency_key"], name="uniq_cpay_org_idemp"
            ),
            models.CheckConstraint(condition=Q(amount__gt=0), name="cpay_amount_pos"),
        ]


class SupplierPayment(PlantScopedModel):
    payment_no = models.CharField(max_length=48)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="payments")
    payment_date = models.DateField(db_index=True)
    amount = models.DecimalField(max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES)
    payment_method = models.CharField(max_length=20, default="bank_transfer")
    reference_no = models.CharField(max_length=100, blank=True, default="")
    idempotency_key = models.CharField(max_length=128)

    class Meta:
        db_table = "supplier_payments"
        ordering = ["-payment_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "idempotency_key"], name="uniq_spay_org_idemp"
            ),
            models.CheckConstraint(condition=Q(amount__gt=0), name="spay_amount_pos"),
        ]
