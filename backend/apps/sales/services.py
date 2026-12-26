"""Sales, weighbridge dispatch, invoice issuance, and party payment services (AC-14)."""
import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.services import log_audit_event
from apps.finance.services import post_journal_entry, seed_default_accounts
from apps.inventory.models import MovementType
from apps.inventory.services import apply_stock_movement
from common.constants import round_money, round_qty

from .models import (
    Customer,
    CustomerPayment,
    Dispatch,
    DispatchStatus,
    Invoice,
    InvoiceStatus,
    Supplier,
    SupplierPayment,
)


def calculate_net_weight(gross_mt: Decimal, tare_mt: Decimal) -> Decimal:
    """Validate weighbridge weights and compute net MT (AC-14)."""
    gross = round_qty(Decimal(gross_mt))
    tare = round_qty(Decimal(tare_mt))
    if gross <= 0 or tare < 0:
        raise ValidationError("Gross weight must be > 0 and tare weight cannot be negative.")
    if tare >= gross:
        raise ValidationError(
            f"Invalid weighbridge reading: tare weight ({tare} MT) must be less than "
            f"gross weight ({gross} MT)."
        )
    return round_qty(gross - tare)


def approve_dispatch(
    *,
    dispatch: Dispatch,
    actor: Any,
    request: Any | None = None,
) -> Dispatch:
    """Atomically approve dispatch and deduct stock once."""
    with transaction.atomic():
        locked = (
            Dispatch.objects.select_for_update()
            .select_related("organization", "plant", "material", "storage_location", "customer")
            .get(pk=dispatch.pk)
        )
        if locked.status != DispatchStatus.DRAFT:
            raise ValidationError("Only draft dispatches can be approved.")

        net_wt = calculate_net_weight(locked.gross_weight_mt, locked.tare_weight_mt)
        apply_stock_movement(
            storage_location=locked.storage_location,
            material=locked.material,
            movement_type=MovementType.DISPATCH_OUT,
            quantity_delta=-net_wt,
            actor=actor,
            source_type="dispatch",
            source_id=str(locked.pk),
            reason=f"Dispatch {locked.dispatch_no} to {locked.customer.name}",
            request=request,
        )

        locked.net_weight_mt = net_wt
        locked.status = DispatchStatus.APPROVED
        locked.approved_by = actor
        locked.approved_at = timezone.now()
        locked.updated_by = actor
        locked.save(
            update_fields=[
                "net_weight_mt",
                "status",
                "approved_by",
                "approved_at",
                "updated_by",
                "updated_at",
            ]
        )
        log_audit_event(
            action="sales.dispatch_approved",
            entity_type="dispatch",
            entity_id=str(locked.pk),
            actor=actor,
            organization=locked.organization,
            plant=locked.plant,
            new_values={
                "dispatch_no": locked.dispatch_no,
                "net_weight_mt": str(net_wt),
                "material": locked.material.code,
            },
            request=request,
        )
    return locked


def issue_invoice(*, invoice: Invoice, actor: Any, request: Any | None = None) -> Invoice:
    """Issue invoice and post accrual journal (Dr 1100 AR / Cr 4000 Sales) — NOT cash."""
    with transaction.atomic():
        locked = (
            Invoice.objects.select_for_update()
            .select_related("organization", "plant", "customer")
            .get(pk=invoice.pk)
        )
        if locked.status != InvoiceStatus.DRAFT:
            raise ValidationError("Only draft invoices can be issued.")

        locked.status = InvoiceStatus.ISSUED
        locked.updated_by = actor
        locked.save(update_fields=["status", "updated_by", "updated_at"])

        if locked.total_amount > 0:
            accts = seed_default_accounts(locked.organization)
            post_journal_entry(
                organization=locked.organization,
                plant=locked.plant,
                entry_date=locked.invoice_date,
                description=f"Invoice {locked.invoice_no} — {locked.customer.name}",
                lines=[
                    {"account": accts["1100"], "debit": locked.total_amount},  # AR
                    {"account": accts["4000"], "credit": locked.total_amount},  # Material Sales
                ],
                actor=actor,
                source_type="invoice",
                source_id=str(locked.pk),
                posting_event="issue",
                request=request,
            )
        log_audit_event(
            action="sales.invoice_issued",
            entity_type="invoice",
            entity_id=str(locked.pk),
            actor=actor,
            organization=locked.organization,
            plant=locked.plant,
            new_values={"invoice_no": locked.invoice_no, "total_amount": str(locked.total_amount)},
            request=request,
        )
    return locked


def record_customer_payment(
    *,
    customer: Customer,
    plant: Any,
    amount: Decimal,
    payment_date: date,
    payment_method: str,
    reference_no: str,
    idempotency_key: str,
    actor: Any,
    invoice: Invoice | None = None,
    request: Any | None = None,
) -> CustomerPayment:
    pay_amt = round_money(Decimal(amount))
    if pay_amt <= 0:
        raise ValidationError("Payment amount must be greater than zero.")

    with transaction.atomic():
        if invoice is not None:
            locked_inv = Invoice.objects.select_for_update().get(pk=invoice.pk)
            if locked_inv.status not in (InvoiceStatus.ISSUED, InvoiceStatus.PARTIALLY_PAID):
                raise ValidationError("Payments can only be applied to issued invoices.")
            if pay_amt > locked_inv.outstanding_amount:
                raise ValidationError("Payment exceeds invoice outstanding amount.")
            locked_inv.paid_amount = round_money(locked_inv.paid_amount + pay_amt)
            locked_inv.status = (
                InvoiceStatus.PAID
                if locked_inv.paid_amount >= locked_inv.total_amount
                else InvoiceStatus.PARTIALLY_PAID
            )
            locked_inv.updated_by = actor
            locked_inv.save(update_fields=["paid_amount", "status", "updated_by", "updated_at"])

        payment = CustomerPayment.objects.create(
            organization=customer.organization,
            plant=plant,
            payment_no=f"RCPT-{uuid.uuid4().hex[:8].upper()}",
            customer=customer,
            invoice=invoice,
            payment_date=payment_date,
            amount=pay_amt,
            payment_method=payment_method,
            reference_no=reference_no.strip(),
            idempotency_key=idempotency_key,
            created_by=actor,
            updated_by=actor,
        )
        accts = seed_default_accounts(customer.organization)
        cash_code = "1000" if payment_method == "cash" else "1010"
        post_journal_entry(
            organization=customer.organization,
            plant=plant,
            entry_date=payment_date,
            description=f"Customer receipt {payment.payment_no} — {customer.name}",
            lines=[
                {"account": accts[cash_code], "debit": pay_amt},
                {"account": accts["1100"], "credit": pay_amt},  # Reduce AR
            ],
            actor=actor,
            source_type="customer_payment",
            source_id=str(payment.pk),
            posting_event="receipt",
            request=request,
        )
    return payment


def record_supplier_payment(
    *,
    supplier: Supplier,
    plant: Any,
    amount: Decimal,
    payment_date: date,
    payment_method: str,
    reference_no: str,
    idempotency_key: str,
    actor: Any,
    request: Any | None = None,
) -> SupplierPayment:
    pay_amt = round_money(Decimal(amount))
    if pay_amt <= 0:
        raise ValidationError("Payment amount must be greater than zero.")
    with transaction.atomic():
        payment = SupplierPayment.objects.create(
            organization=supplier.organization,
            plant=plant,
            payment_no=f"SPAY-{uuid.uuid4().hex[:8].upper()}",
            supplier=supplier,
            payment_date=payment_date,
            amount=pay_amt,
            payment_method=payment_method,
            reference_no=reference_no.strip(),
            idempotency_key=idempotency_key,
            created_by=actor,
            updated_by=actor,
        )
        accts = seed_default_accounts(supplier.organization)
        cash_code = "1000" if payment_method == "cash" else "1010"
        post_journal_entry(
            organization=supplier.organization,
            plant=plant,
            entry_date=payment_date,
            description=f"Supplier payment {payment.payment_no} — {supplier.name}",
            lines=[
                {"account": accts["2000"], "debit": pay_amt},  # Reduce AP
                {"account": accts[cash_code], "credit": pay_amt},
            ],
            actor=actor,
            source_type="supplier_payment",
            source_id=str(payment.pk),
            posting_event="payment",
            request=request,
        )
    return payment
