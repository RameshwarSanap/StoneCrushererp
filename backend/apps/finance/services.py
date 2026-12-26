"""Core finance services: CoA seeding, idempotency guard, balanced double-entry journals."""
import hashlib
import json
import uuid
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.audit.services import log_audit_event
from apps.organizations.models import Organization, Plant
from common.constants import round_money

from .models import (
    Account,
    AccountType,
    IdempotencyRecord,
    JournalEntry,
    JournalLine,
    JournalStatus,
)

DEFAULT_ACCOUNTS: list[tuple[str, str, str]] = [
    ("1000", "Cash in Hand", AccountType.ASSET),
    ("1010", "Bank Account", AccountType.ASSET),
    ("1100", "Accounts Receivable", AccountType.ASSET),
    ("1200", "Employee Advances", AccountType.ASSET),
    ("1300", "Diesel Tank Inventory", AccountType.ASSET),
    ("2000", "Accounts Payable", AccountType.LIABILITY),
    ("2100", "Salaries Payable", AccountType.LIABILITY),
    ("3000", "Owner Equity", AccountType.EQUITY),
    ("4000", "Material Sales", AccountType.INCOME),
    ("4100", "Transportation Income", AccountType.INCOME),
    ("4900", "Other Income", AccountType.INCOME),
    ("5000", "Salaries & Wages Expense", AccountType.EXPENSE),
    ("5100", "Diesel Expense", AccountType.EXPENSE),
    ("5200", "Vehicle Maintenance Expense", AccountType.EXPENSE),
    ("5300", "Machinery Maintenance Expense", AccountType.EXPENSE),
    ("5400", "Electricity Expense", AccountType.EXPENSE),
    ("5500", "Raw Material Purchases", AccountType.EXPENSE),
    ("5900", "Other Expenses", AccountType.EXPENSE),
]


class IdempotencyConflictError(Exception):
    """Raised when the same Idempotency-Key is reused with a different request payload."""


def hash_request_payload(payload: Any) -> str:
    canonical = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def run_idempotent(
    *,
    organization: Organization,
    scope: str,
    key: str,
    payload: Any,
    operation: Callable[[], tuple[int, dict[str, Any]]],
) -> tuple[int, dict[str, Any], bool]:
    """Execute `operation` at most once per `(organization, scope, key)`.

    Returns `(status_code, response_body, replayed)`.
    """
    cleaned_key = (key or "").strip()
    if not cleaned_key:
        raise ValidationError("Idempotency-Key header is required for this operation.")
    req_hash = hash_request_payload(payload)

    with transaction.atomic():
        existing = (
            IdempotencyRecord.objects.select_for_update()
            .filter(organization=organization, scope=scope, key=cleaned_key)
            .first()
        )
        if existing is not None:
            if existing.request_hash != req_hash:
                raise IdempotencyConflictError(
                    "This Idempotency-Key was already used with a different request payload."
                )
            return existing.status_code, existing.response_body, True

        status_code, body = operation()
        safe_body = json.loads(json.dumps(body, default=str))
        IdempotencyRecord.objects.create(
            organization=organization,
            scope=scope,
            key=cleaned_key,
            request_hash=req_hash,
            status_code=status_code,
            response_body=safe_body,
        )
        return status_code, safe_body, False


def seed_default_accounts(organization: Organization) -> dict[str, Account]:
    """Idempotently ensure default Indian stone crusher Chart of Accounts exists."""
    accounts: dict[str, Account] = {}
    for code, name, acct_type in DEFAULT_ACCOUNTS:
        acct, _ = Account.objects.get_or_create(
            organization=organization,
            code=code,
            defaults={"name": name, "account_type": acct_type, "is_system": True},
        )
        accounts[code] = acct
    return accounts


def post_journal_entry(
    *,
    organization: Organization,
    plant: Plant | None,
    entry_date: date,
    description: str,
    lines: list[dict[str, Any]],
    actor: Any,
    source_type: str = "",
    source_id: str = "",
    posting_event: str = "",
    reason: str = "",
    request: Any | None = None,
) -> JournalEntry:
    """Validate and atomically post a balanced double-entry JournalEntry."""
    if len(lines) < 2:
        raise ValidationError("A journal entry requires at least two lines.")

    total_debit = Decimal("0.00")
    total_credit = Decimal("0.00")
    validated_lines: list[tuple[Account, Decimal, Decimal, str]] = []

    for raw in lines:
        acct: Account = raw["account"]
        if acct.organization_id != organization.pk:
            raise ValidationError("All journal accounts must belong to the same organization.")
        debit = round_money(Decimal(raw.get("debit", "0.00")))
        credit = round_money(Decimal(raw.get("credit", "0.00")))
        if debit < 0 or credit < 0:
            raise ValidationError("Journal line amounts cannot be negative.")
        if (debit > 0 and credit > 0) or (debit == 0 and credit == 0):
            raise ValidationError("Each journal line must have either a debit or a credit > 0.")
        total_debit += debit
        total_credit += credit
        validated_lines.append((acct, debit, credit, str(raw.get("description", "")).strip()))

    if total_debit != total_credit:
        raise ValidationError(
            f"Unbalanced journal entry: debits (₹{total_debit}) != credits (₹{total_credit})."
        )

    with transaction.atomic():
        entry_no = f"JE-{entry_date.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        entry = JournalEntry.objects.create(
            organization=organization,
            plant=plant,
            entry_no=entry_no,
            entry_date=entry_date,
            description=description.strip(),
            source_type=source_type,
            source_id=str(source_id) if source_id else "",
            posting_event=posting_event,
            status=JournalStatus.POSTED,
            reason=reason.strip(),
            created_by=actor if actor and getattr(actor, "is_authenticated", False) else None,
            updated_by=actor if actor and getattr(actor, "is_authenticated", False) else None,
        )
        JournalLine.objects.bulk_create(
            [
                JournalLine(
                    journal_entry=entry,
                    account=acct,
                    debit=debit,
                    credit=credit,
                    description=desc,
                )
                for acct, debit, credit, desc in validated_lines
            ]
        )
        log_audit_event(
            action="finance.journal_posted",
            entity_type="journal_entry",
            entity_id=str(entry.pk),
            actor=actor,
            organization=organization,
            plant=plant,
            new_values={
                "entry_no": entry.entry_no,
                "total_debit": str(total_debit),
                "total_credit": str(total_credit),
                "source_type": source_type,
                "source_id": str(source_id),
            },
            reason=reason,
            request=request,
        )
    return entry


def reverse_journal_entry(
    *,
    entry: JournalEntry,
    reversal_date: date,
    reason: str,
    actor: Any,
    request: Any | None = None,
) -> JournalEntry:
    """Create a linked compensating reversal entry (AC-11); never delete originals."""
    if not reason.strip():
        raise ValidationError("A reason is required to reverse a finalized journal entry.")

    with transaction.atomic():
        locked = JournalEntry.objects.select_for_update().get(pk=entry.pk)
        if locked.status == JournalStatus.REVERSED:
            raise ValidationError("This journal entry has already been reversed.")

        rev_lines = [
            {
                "account": line.account,
                "debit": line.credit,
                "credit": line.debit,
                "description": f"Reversal of {locked.entry_no}: {line.description}",
            }
            for line in locked.lines.select_related("account").all()
        ]
        reversal = post_journal_entry(
            organization=locked.organization,
            plant=locked.plant,
            entry_date=reversal_date,
            description=f"REVERSAL: {locked.description}",
            lines=rev_lines,
            actor=actor,
            source_type="journal_reversal",
            source_id=str(locked.pk),
            posting_event="reversal",
            reason=reason,
            request=request,
        )
        reversal.reversal_of = locked
        reversal.save(update_fields=["reversal_of", "updated_at"])

        locked.status = JournalStatus.REVERSED
        locked.updated_by = actor
        locked.save(update_fields=["status", "updated_by", "updated_at"])

        log_audit_event(
            action="finance.journal_reversed",
            entity_type="journal_entry",
            entity_id=str(locked.pk),
            actor=actor,
            organization=locked.organization,
            plant=locked.plant,
            new_values={
                "reversal_entry_id": str(reversal.pk),
                "reversal_entry_no": reversal.entry_no,
            },
            reason=reason,
            request=request,
        )
    return reversal
