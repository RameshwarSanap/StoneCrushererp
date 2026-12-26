"""Cash transaction approval and cash-flow vs accrual summary selectors."""
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum

from apps.audit.services import log_audit_event
from common.constants import round_money

from .models import AccountType, CashTransaction, CashTxnStatus, CashTxnType, JournalLine
from .services import post_journal_entry, seed_default_accounts


def approve_cash_transaction(
    *,
    txn: CashTransaction,
    actor: Any,
    request: Any | None = None,
) -> CashTransaction:
    with transaction.atomic():
        locked = (
            CashTransaction.objects.select_for_update()
            .select_related("organization", "plant", "account")
            .get(pk=txn.pk)
        )
        if locked.status != CashTxnStatus.DRAFT:
            raise ValidationError("Only draft cash transactions can be approved.")

        accts = seed_default_accounts(locked.organization)
        cash_acct = accts["1000"] if locked.payment_method == "cash" else accts["1010"]

        if locked.txn_type == CashTxnType.INCOME:
            lines = [
                {"account": cash_acct, "debit": locked.amount},
                {"account": locked.account, "credit": locked.amount},
            ]
        else:
            lines = [
                {"account": locked.account, "debit": locked.amount},
                {"account": cash_acct, "credit": locked.amount},
            ]

        post_journal_entry(
            organization=locked.organization,
            plant=locked.plant,
            entry_date=locked.txn_date,
            description=f"{locked.txn_type.title()} {locked.txn_no}: {locked.description}",
            lines=lines,
            actor=actor,
            source_type="cash_txn",
            source_id=str(locked.pk),
            posting_event="approved",
            request=request,
        )
        locked.status = CashTxnStatus.APPROVED
        locked.updated_by = actor
        locked.save(update_fields=["status", "updated_by", "updated_at"])

        log_audit_event(
            action="finance.cash_txn_approved",
            entity_type="cash_transaction",
            entity_id=str(locked.pk),
            actor=actor,
            organization=locked.organization,
            plant=locked.plant,
            new_values={"txn_type": locked.txn_type, "amount": str(locked.amount)},
            request=request,
        )
    return locked


def compute_cash_flow_summary(
    *,
    organization_id: UUID,
    plant_ids: set[UUID] | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, str]:
    """Return cash flow separately from accrued revenue/expenses and AR/AP.

    Never labels `income - cash expenses` as net profit.
    """
    qs = JournalLine.objects.filter(
        journal_entry__organization_id=organization_id,
        journal_entry__status="posted",
    )
    if plant_ids is not None:
        qs = qs.filter(journal_entry__plant_id__in=plant_ids)
    if date_from:
        qs = qs.filter(journal_entry__entry_date__gte=date_from)
    if date_to:
        qs = qs.filter(journal_entry__entry_date__lte=date_to)

    def _sum(qs_sub: Any, field: str) -> Decimal:
        return round_money(Decimal(qs_sub.aggregate(total=Sum(field))["total"] or "0.00"))

    cash_in = _sum(qs.filter(account__code__in=["1000", "1010"]), "debit")
    cash_out = _sum(qs.filter(account__code__in=["1000", "1010"]), "credit")
    revenue_accrued = _sum(qs.filter(account__account_type=AccountType.INCOME), "credit")
    expenses_accrued = _sum(qs.filter(account__account_type=AccountType.EXPENSE), "debit")

    ar_dr = _sum(qs.filter(account__code="1100"), "debit")
    ar_cr = _sum(qs.filter(account__code="1100"), "credit")
    ap_cr = _sum(qs.filter(account__code="2000"), "credit")
    ap_dr = _sum(qs.filter(account__code="2000"), "debit")

    return {
        "cash_inflows": str(cash_in),
        "cash_outflows": str(cash_out),
        "operating_cash_surplus_deficit": str(cash_in - cash_out),
        "revenue_accrued": str(revenue_accrued),
        "expenses_accrued": str(expenses_accrued),
        "customer_receivables": str(max(Decimal("0.00"), ar_dr - ar_cr)),
        "supplier_payables": str(max(Decimal("0.00"), ap_cr - ap_dr)),
    }
