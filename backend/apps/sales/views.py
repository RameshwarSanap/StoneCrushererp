import uuid
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from apps.accounts.permissions import require_permission
from apps.accounts.selectors import get_allowed_plant_ids, scope_queryset_to_user
from apps.finance.services import IdempotencyConflictError, run_idempotent
from apps.inventory.services import InsufficientStockError
from common.constants import round_money

from .models import Customer, CustomerPayment, Dispatch, Invoice, Supplier, SupplierPayment
from .services import (
    approve_dispatch,
    calculate_net_weight,
    issue_invoice,
    record_customer_payment,
    record_supplier_payment,
)


class CustomerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Customer
        fields = [
            "id",
            "code",
            "name",
            "mobile_number",
            "email",
            "address",
            "gstin",
            "opening_balance",
            "is_active",
        ]
        read_only_fields = ["id", "is_active"]


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = [
            "id",
            "code",
            "name",
            "mobile_number",
            "email",
            "address",
            "gstin",
            "opening_balance",
            "is_active",
        ]
        read_only_fields = ["id", "is_active"]


class DispatchSerializer(serializers.ModelSerializer):
    customer_name = serializers.CharField(source="customer.name", read_only=True)
    material_name = serializers.CharField(source="material.name", read_only=True)

    class Meta:
        model = Dispatch
        fields = [
            "id",
            "dispatch_no",
            "plant",
            "customer",
            "customer_name",
            "material",
            "material_name",
            "storage_location",
            "vehicle",
            "driver",
            "dispatch_date",
            "delivery_location",
            "gross_weight_mt",
            "tare_weight_mt",
            "net_weight_mt",
            "status",
            "approved_at",
        ]
        read_only_fields = [
            "id",
            "dispatch_no",
            "customer_name",
            "material_name",
            "net_weight_mt",
            "status",
            "approved_at",
        ]

    def validate(self, attrs: dict[str, object]) -> dict[str, object]:
        gross = attrs.get("gross_weight_mt")
        tare = attrs.get("tare_weight_mt")
        if gross is not None and tare is not None:
            try:
                attrs["net_weight_mt"] = calculate_net_weight(gross, tare)  # type: ignore[arg-type]
            except DjangoValidationError as exc:
                raise serializers.ValidationError(exc.messages) from exc
        return attrs


class InvoiceSerializer(serializers.ModelSerializer):
    customer_name = serializers.CharField(source="customer.name", read_only=True)
    outstanding_amount = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)

    class Meta:
        model = Invoice
        fields = [
            "id",
            "invoice_no",
            "plant",
            "customer",
            "customer_name",
            "dispatch",
            "invoice_date",
            "due_date",
            "subtotal",
            "discount_total",
            "tax_rate_pct",
            "tax_total",
            "total_amount",
            "paid_amount",
            "outstanding_amount",
            "status",
            "notes",
        ]
        read_only_fields = [
            "id",
            "invoice_no",
            "customer_name",
            "tax_total",
            "total_amount",
            "paid_amount",
            "outstanding_amount",
            "status",
        ]

    def validate(self, attrs: dict[str, object]) -> dict[str, object]:
        sub = round_money(Decimal(str(attrs.get("subtotal", "0.00"))))
        disc = round_money(Decimal(str(attrs.get("discount_total", "0.00"))))
        tax_pct = Decimal(str(attrs.get("tax_rate_pct", "0.00")))
        taxable = max(Decimal("0.00"), sub - disc)
        tax_total = round_money(taxable * (tax_pct / Decimal("100.00")))
        attrs["tax_total"] = tax_total
        attrs["total_amount"] = round_money(taxable + tax_total)
        return attrs


class CustomerPaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomerPayment
        fields = [
            "id",
            "payment_no",
            "plant",
            "customer",
            "invoice",
            "payment_date",
            "amount",
            "payment_method",
            "reference_no",
        ]
        read_only_fields = ["id", "payment_no"]


class SupplierPaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = SupplierPayment
        fields = [
            "id",
            "payment_no",
            "plant",
            "supplier",
            "payment_date",
            "amount",
            "payment_method",
            "reference_no",
        ]
        read_only_fields = ["id", "payment_no"]


class CustomerViewSet(ModelViewSet):
    serializer_class = CustomerSerializer
    search_fields = ["code", "name", "mobile_number"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_permissions(self):
        if self.action in ("create", "partial_update"):
            return [require_permission("sales.manage")()]
        return [require_permission("sales.view")()]

    def get_queryset(self):
        return Customer.objects.filter(organization_id=self.request.user.organization_id)  # type: ignore[union-attr]

    def perform_create(self, serializer: CustomerSerializer) -> None:
        serializer.save(
            organization_id=self.request.user.organization_id,  # type: ignore[union-attr]
            created_by=self.request.user,
            updated_by=self.request.user,
        )


class SupplierViewSet(ModelViewSet):
    serializer_class = SupplierSerializer
    search_fields = ["code", "name", "mobile_number"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_permissions(self):
        if self.action in ("create", "partial_update"):
            return [require_permission("sales.manage")()]
        return [require_permission("sales.view")()]

    def get_queryset(self):
        return Supplier.objects.filter(organization_id=self.request.user.organization_id)  # type: ignore[union-attr]

    def perform_create(self, serializer: SupplierSerializer) -> None:
        serializer.save(
            organization_id=self.request.user.organization_id,  # type: ignore[union-attr]
            created_by=self.request.user,
            updated_by=self.request.user,
        )


class DispatchViewSet(ModelViewSet):
    serializer_class = DispatchSerializer
    filterset_fields = ["plant", "status", "customer", "material"]
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        if self.action == "approve":
            return [require_permission("dispatch.approve")()]
        if self.action == "create":
            return [require_permission("dispatch.record")()]
        return [require_permission("sales.view")()]

    def get_queryset(self):
        return scope_queryset_to_user(
            Dispatch.objects.select_related("customer", "material"),
            self.request.user,  # type: ignore[arg-type]
        )

    def perform_create(self, serializer: DispatchSerializer) -> None:
        plant = serializer.validated_data["plant"]
        if plant.pk not in get_allowed_plant_ids(self.request.user):  # type: ignore[arg-type]
            raise ValidationError({"plant": "Plant not authorized."})
        serializer.save(
            organization_id=self.request.user.organization_id,  # type: ignore[union-attr]
            dispatch_no=f"DSP-{uuid.uuid4().hex[:8].upper()}",
            created_by=self.request.user,
            updated_by=self.request.user,
        )

    @action(detail=True, methods=["post"])
    def approve(self, request: Request, pk: str | None = None) -> Response:
        dispatch = self.get_object()
        try:
            updated = approve_dispatch(dispatch=dispatch, actor=request.user, request=request)
        except InsufficientStockError as exc:
            return Response(
                {"error": {"code": "insufficient_stock", "message": str(exc), "details": {}}},
                status=status.HTTP_409_CONFLICT,
            )
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        return Response(DispatchSerializer(updated).data)


class InvoiceViewSet(ModelViewSet):
    serializer_class = InvoiceSerializer
    filterset_fields = ["plant", "status", "customer"]
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        if self.action in ("create", "issue"):
            return [require_permission("finance.manage")()]
        return [require_permission("sales.view")()]

    def get_queryset(self):
        return scope_queryset_to_user(
            Invoice.objects.select_related("customer"), self.request.user  # type: ignore[arg-type]
        )

    def perform_create(self, serializer: InvoiceSerializer) -> None:
        plant = serializer.validated_data["plant"]
        if plant.pk not in get_allowed_plant_ids(self.request.user):  # type: ignore[arg-type]
            raise ValidationError({"plant": "Plant not authorized."})
        serializer.save(
            organization_id=self.request.user.organization_id,  # type: ignore[union-attr]
            invoice_no=f"INV-{uuid.uuid4().hex[:8].upper()}",
            created_by=self.request.user,
            updated_by=self.request.user,
        )

    @action(detail=True, methods=["post"])
    def issue(self, request: Request, pk: str | None = None) -> Response:
        inv = self.get_object()
        try:
            updated = issue_invoice(invoice=inv, actor=request.user, request=request)
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        return Response(InvoiceSerializer(updated).data)


class CustomerPaymentViewSet(ModelViewSet):
    serializer_class = CustomerPaymentSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        if self.action == "create":
            return [require_permission("finance.manage")()]
        return [require_permission("finance.view")()]

    def get_queryset(self):
        return scope_queryset_to_user(
            CustomerPayment.objects.all(), self.request.user  # type: ignore[arg-type]
        )

    def create(self, request: Request, *args: object, **kwargs: object) -> Response:
        idemp_key = request.headers.get("Idempotency-Key", "").strip()
        if not idemp_key:
            raise ValidationError("Idempotency-Key header is required.")
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data

        def _op() -> tuple[int, dict[str, object]]:
            pay = record_customer_payment(
                customer=d["customer"],
                plant=d["plant"],
                amount=d["amount"],
                payment_date=d["payment_date"],
                payment_method=d["payment_method"],
                reference_no=d.get("reference_no", ""),
                idempotency_key=idemp_key,
                actor=request.user,
                invoice=d.get("invoice"),
                request=request,
            )
            return status.HTTP_201_CREATED, dict(CustomerPaymentSerializer(pay).data)

        try:
            code, body, replayed = run_idempotent(
                organization=request.user.organization,  # type: ignore[arg-type]
                scope="customer_payment",
                key=idemp_key,
                payload=request.data,
                operation=_op,
            )
        except IdempotencyConflictError as exc:
            return Response(
                {"error": {"code": "idempotency_conflict", "message": str(exc), "details": {}}},
                status=status.HTTP_409_CONFLICT,
            )
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        resp = Response(body, status=code)
        resp["X-Idempotent-Replay"] = "true" if replayed else "false"
        return resp


class SupplierPaymentViewSet(ModelViewSet):
    serializer_class = SupplierPaymentSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        if self.action == "create":
            return [require_permission("finance.manage")()]
        return [require_permission("finance.view")()]

    def get_queryset(self):
        return scope_queryset_to_user(
            SupplierPayment.objects.all(), self.request.user  # type: ignore[arg-type]
        )

    def create(self, request: Request, *args: object, **kwargs: object) -> Response:
        idemp_key = request.headers.get("Idempotency-Key", "").strip()
        if not idemp_key:
            raise ValidationError("Idempotency-Key header is required.")
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data

        def _op() -> tuple[int, dict[str, object]]:
            pay = record_supplier_payment(
                supplier=d["supplier"],
                plant=d["plant"],
                amount=d["amount"],
                payment_date=d["payment_date"],
                payment_method=d["payment_method"],
                reference_no=d.get("reference_no", ""),
                idempotency_key=idemp_key,
                actor=request.user,
                request=request,
            )
            return status.HTTP_201_CREATED, dict(SupplierPaymentSerializer(pay).data)

        try:
            code, body, replayed = run_idempotent(
                organization=request.user.organization,  # type: ignore[arg-type]
                scope="supplier_payment",
                key=idemp_key,
                payload=request.data,
                operation=_op,
            )
        except IdempotencyConflictError as exc:
            return Response(
                {"error": {"code": "idempotency_conflict", "message": str(exc), "details": {}}},
                status=status.HTTP_409_CONFLICT,
            )
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        resp = Response(body, status=code)
        resp["X-Idempotent-Replay"] = "true" if replayed else "false"
        return resp
