import uuid
from datetime import date

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ModelViewSet, ReadOnlyModelViewSet

from apps.accounts.permissions import require_permission
from apps.accounts.selectors import get_allowed_plant_ids, scope_queryset_to_user

from .cashflow import approve_cash_transaction, compute_cash_flow_summary
from .models import Account, CashTransaction, JournalEntry, JournalLine
from .services import reverse_journal_entry, seed_default_accounts


class AccountSerializer(serializers.ModelSerializer):
    class Meta:
        model = Account
        fields = ["id", "code", "name", "account_type", "is_system", "is_active"]
        read_only_fields = ["id", "is_system"]


class JournalLineSerializer(serializers.ModelSerializer):
    account_code = serializers.CharField(source="account.code", read_only=True)
    account_name = serializers.CharField(source="account.name", read_only=True)

    class Meta:
        model = JournalLine
        fields = ["id", "account", "account_code", "account_name", "debit", "credit", "description"]
        read_only_fields = fields


class JournalEntrySerializer(serializers.ModelSerializer):
    lines = JournalLineSerializer(many=True, read_only=True)
    plant_code = serializers.CharField(source="plant.code", read_only=True, default=None)

    class Meta:
        model = JournalEntry
        fields = [
            "id",
            "entry_no",
            "entry_date",
            "description",
            "plant_code",
            "source_type",
            "source_id",
            "posting_event",
            "status",
            "reversal_of",
            "reason",
            "lines",
            "created_at",
        ]
        read_only_fields = fields


class CashTransactionSerializer(serializers.ModelSerializer):
    account_name = serializers.CharField(source="account.name", read_only=True)

    class Meta:
        model = CashTransaction
        fields = [
            "id",
            "txn_no",
            "plant",
            "txn_date",
            "txn_type",
            "category",
            "account",
            "account_name",
            "payment_method",
            "amount",
            "reference_no",
            "description",
            "status",
            "created_at",
        ]
        read_only_fields = ["id", "txn_no", "account_name", "status", "created_at"]


class AccountViewSet(ModelViewSet):
    serializer_class = AccountSerializer
    search_fields = ["code", "name"]
    filterset_fields = ["account_type", "is_active"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_permissions(self):
        if self.action in ("create", "partial_update", "seed_defaults"):
            return [require_permission("finance.manage")()]
        return [require_permission("finance.view")()]

    def get_queryset(self):
        return Account.objects.filter(organization_id=self.request.user.organization_id)  # type: ignore[union-attr]

    def perform_create(self, serializer: AccountSerializer) -> None:
        serializer.save(
            organization_id=self.request.user.organization_id,  # type: ignore[union-attr]
            created_by=self.request.user,
            updated_by=self.request.user,
        )

    @action(detail=False, methods=["post"], url_path="seed-defaults")
    def seed_defaults(self, request: Request) -> Response:
        created = seed_default_accounts(request.user.organization)  # type: ignore[union-attr]
        return Response({"count": len(created)})


class JournalEntryViewSet(ReadOnlyModelViewSet):
    serializer_class = JournalEntrySerializer
    filterset_fields = ["status", "source_type", "plant"]
    search_fields = ["entry_no", "description", "source_id"]
    ordering_fields = ["entry_date", "created_at"]

    def get_permissions(self):
        if self.action == "reverse":
            return [require_permission("finance.approve")()]
        return [require_permission("finance.view")()]

    def get_queryset(self):
        return (
            JournalEntry.objects.select_related("plant")
            .prefetch_related("lines__account")
            .filter(organization_id=self.request.user.organization_id)  # type: ignore[union-attr]
        )

    def get_object(self):
        try:
            return super().get_object()
        except Exception as exc:
            raise NotFound("Journal entry not found.") from exc

    @action(detail=True, methods=["post"])
    def reverse(self, request: Request, pk: str | None = None) -> Response:
        entry = self.get_object()
        reason = str(request.data.get("reason", "")).strip()
        try:
            rev = reverse_journal_entry(
                entry=entry,
                reversal_date=date.today(),
                reason=reason,
                actor=request.user,
                request=request,
            )
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        return Response(JournalEntrySerializer(rev).data, status=status.HTTP_201_CREATED)


class CashTransactionViewSet(ModelViewSet):
    serializer_class = CashTransactionSerializer
    filterset_fields = ["plant", "txn_type", "status"]
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        if self.action == "approve":
            return [require_permission("finance.approve")()]
        if self.action == "create":
            return [require_permission("finance.manage")()]
        return [require_permission("finance.view")()]

    def get_queryset(self):
        return scope_queryset_to_user(
            CashTransaction.objects.select_related("account"),
            self.request.user,  # type: ignore[arg-type]
        )

    def perform_create(self, serializer: CashTransactionSerializer) -> None:
        plant = serializer.validated_data["plant"]
        if plant.pk not in get_allowed_plant_ids(self.request.user):  # type: ignore[arg-type]
            raise ValidationError({"plant": "Plant not authorized."})
        idemp = self.request.headers.get("Idempotency-Key", "").strip() or uuid.uuid4().hex
        serializer.save(
            organization_id=self.request.user.organization_id,  # type: ignore[union-attr]
            txn_no=f"CSH-{uuid.uuid4().hex[:8].upper()}",
            idempotency_key=idemp,
            created_by=self.request.user,
            updated_by=self.request.user,
        )

    @action(detail=True, methods=["post"])
    def approve(self, request: Request, pk: str | None = None) -> Response:
        txn = self.get_object()
        try:
            updated = approve_cash_transaction(txn=txn, actor=request.user, request=request)
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        return Response(CashTransactionSerializer(updated).data)


class CashFlowSummaryView(APIView):
    permission_classes = [require_permission("finance.view")]

    def get(self, request: Request) -> Response:
        plant_id = request.query_params.get("plant")
        allowed = get_allowed_plant_ids(request.user)  # type: ignore[arg-type]
        target_plants = allowed
        if plant_id:
            try:
                parsed = uuid.UUID(plant_id)
            except ValueError as exc:
                raise ValidationError("Invalid plant UUID.") from exc
            if parsed not in allowed:
                raise NotFound("Plant not found.")
            target_plants = {parsed}

        summary = compute_cash_flow_summary(
            organization_id=request.user.organization_id,  # type: ignore[union-attr]
            plant_ids=target_plants,
        )
        return Response(summary)
