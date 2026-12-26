"""Finance core models: Chart of Accounts, Balanced Double-Entry Journal, Idempotency."""
from decimal import Decimal

from django.core.exceptions import PermissionDenied
from django.db import models
from django.db.models import Q

from common.constants import MONEY_DECIMAL_PLACES, MONEY_MAX_DIGITS
from common.models import SoftDeactivatableModel, TimestampedModel, UUIDModel


class AccountType(models.TextChoices):
    ASSET = "asset", "Asset"
    LIABILITY = "liability", "Liability"
    EQUITY = "equity", "Equity"
    INCOME = "income", "Income"
    EXPENSE = "expense", "Expense"


class Account(UUIDModel, TimestampedModel, SoftDeactivatableModel):
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="accounts",
    )
    code = models.CharField(max_length=24)
    name = models.CharField(max_length=120)
    account_type = models.CharField(max_length=20, choices=AccountType.choices)
    is_system = models.BooleanField(default=False)

    class Meta:
        db_table = "accounts"
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "code"], name="uniq_account_org_code"
            ),
        ]
        indexes = [
            models.Index(fields=["organization", "account_type"], name="idx_acct_org_type"),
        ]

    def __str__(self) -> str:
        return f"{self.code} — {self.name}"


class JournalStatus(models.TextChoices):
    POSTED = "posted", "Posted"
    REVERSED = "reversed", "Reversed"


class JournalEntry(UUIDModel, TimestampedModel):
    """Immutable balanced double-entry journal header.

    Corrections MUST use linked reversal/adjustment entries — never deletion or mutation.
    """

    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="journal_entries",
    )
    plant = models.ForeignKey(
        "organizations.Plant",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="journal_entries",
    )
    entry_no = models.CharField(max_length=48)
    entry_date = models.DateField(db_index=True)
    description = models.CharField(max_length=255)
    source_type = models.CharField(max_length=40, blank=True, default="", db_index=True)
    source_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    posting_event = models.CharField(max_length=40, blank=True, default="")
    status = models.CharField(
        max_length=16,
        choices=JournalStatus.choices,
        default=JournalStatus.POSTED,
        db_index=True,
    )
    reversal_of = models.OneToOneField(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reversed_by",
    )
    reason = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "journal_entries"
        ordering = ["-entry_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "entry_no"], name="uniq_journal_org_entry_no"
            ),
            models.UniqueConstraint(
                fields=["organization", "source_type", "source_id", "posting_event"],
                condition=~Q(source_type=""),
                name="uniq_journal_source_posting",
            ),
        ]
        indexes = [
            models.Index(fields=["organization", "-entry_date"], name="idx_je_org_date"),
        ]

    def delete(self, *args: object, **kwargs: object) -> tuple[int, dict[str, int]]:
        raise PermissionDenied("Journal entries are immutable and cannot be deleted.")

    def __str__(self) -> str:
        return f"{self.entry_no} ({self.entry_date})"


class JournalLine(UUIDModel):
    journal_entry = models.ForeignKey(
        JournalEntry,
        on_delete=models.PROTECT,
        related_name="lines",
    )
    account = models.ForeignKey(
        Account,
        on_delete=models.PROTECT,
        related_name="journal_lines",
    )
    debit = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS,
        decimal_places=MONEY_DECIMAL_PLACES,
        default=Decimal("0.00"),
    )
    credit = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS,
        decimal_places=MONEY_DECIMAL_PLACES,
        default=Decimal("0.00"),
    )
    description = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "journal_lines"
        constraints = [
            models.CheckConstraint(
                condition=(Q(debit__gt=0) & Q(credit=0)) | (Q(credit__gt=0) & Q(debit=0)),
                name="journal_line_one_sided_positive",
            ),
        ]
        indexes = [
            models.Index(fields=["account", "journal_entry"], name="idx_jl_acct_je"),
        ]

    def save(self, *args: object, **kwargs: object) -> None:
        if not self._state.adding:
            raise PermissionDenied("Journal lines are immutable and cannot be modified.")
        super().save(*args, **kwargs)  # type: ignore[arg-type]

    def delete(self, *args: object, **kwargs: object) -> tuple[int, dict[str, int]]:
        raise PermissionDenied("Journal lines are immutable and cannot be deleted.")


class IdempotencyRecord(UUIDModel):
    """Persists idempotency keys per org/scope to prevent duplicate financial mutations."""

    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.CASCADE,
        related_name="idempotency_records",
    )
    scope = models.CharField(max_length=64)
    key = models.CharField(max_length=128)
    request_hash = models.CharField(max_length=64)
    status_code = models.PositiveSmallIntegerField()
    response_body = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "idempotency_keys"
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "scope", "key"],
                name="uniq_idempotency_org_scope_key",
            ),
            models.CheckConstraint(condition=~Q(key=""), name="idempotency_key_not_empty"),
        ]
        indexes = [
            models.Index(fields=["created_at"], name="idx_idemp_created"),
        ]


class CashTxnType(models.TextChoices):
    INCOME = "income", "Income"
    EXPENSE = "expense", "Expense"


class CashTxnStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    APPROVED = "approved", "Approved"
    REVERSED = "reversed", "Reversed"


class CashTransaction(UUIDModel, TimestampedModel):
    """Operational daily income/expense entry linked once to balanced JournalEntry."""

    organization = models.ForeignKey(
        "organizations.Organization", on_delete=models.PROTECT, related_name="cash_transactions"
    )
    plant = models.ForeignKey(
        "organizations.Plant", on_delete=models.PROTECT, related_name="cash_transactions"
    )
    txn_no = models.CharField(max_length=48)
    txn_date = models.DateField(db_index=True)
    txn_type = models.CharField(max_length=16, choices=CashTxnType.choices)
    category = models.CharField(max_length=48)
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="cash_txns")
    payment_method = models.CharField(max_length=20, default="cash")
    amount = models.DecimalField(max_digits=MONEY_MAX_DIGITS, decimal_places=MONEY_DECIMAL_PLACES)
    reference_no = models.CharField(max_length=100, blank=True, default="")
    description = models.CharField(max_length=255)
    status = models.CharField(
        max_length=16, choices=CashTxnStatus.choices, default=CashTxnStatus.DRAFT, db_index=True
    )
    idempotency_key = models.CharField(max_length=128)

    class Meta:
        db_table = "cash_transactions"
        ordering = ["-txn_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "txn_no"], name="uniq_cash_txn_org_no"
            ),
            models.UniqueConstraint(
                fields=["organization", "idempotency_key"], name="uniq_cash_txn_org_idemp"
            ),
            models.CheckConstraint(condition=Q(amount__gt=0), name="cash_txn_amount_pos"),
        ]
