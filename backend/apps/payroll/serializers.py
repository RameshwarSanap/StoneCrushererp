from decimal import Decimal

from rest_framework import serializers

from .models import (
    EmployeeAdvance,
    PaymentBatch,
    PaymentMethod,
    PayrollPeriod,
    PayrollRecord,
    ReportUploadQueue,
    SalaryPayment,
)


class PayrollPeriodSerializer(serializers.ModelSerializer):
    plant_code = serializers.CharField(source="plant.code", read_only=True)
    record_count = serializers.SerializerMethodField()

    class Meta:
        model = PayrollPeriod
        fields = [
            "id",
            "plant",
            "plant_code",
            "year",
            "month",
            "status",
            "locked_at",
            "record_count",
            "created_at",
        ]
        read_only_fields = ["id", "plant_code", "status", "locked_at", "record_count", "created_at"]

    def get_record_count(self, obj: PayrollPeriod) -> int:
        return obj.records.count()


class PayrollRecordSerializer(serializers.ModelSerializer):
    employee_code = serializers.CharField(source="employee.employee_code", read_only=True)
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    designation_name = serializers.SerializerMethodField()
    earned_salary = serializers.SerializerMethodField()
    slip_no = serializers.SerializerMethodField()
    pending_amount = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    year = serializers.IntegerField(source="payroll_period.year", read_only=True)
    month = serializers.IntegerField(source="payroll_period.month", read_only=True)

    class Meta:
        model = PayrollRecord
        fields = [
            "id",
            "payroll_period",
            "year",
            "month",
            "employee",
            "employee_code",
            "employee_name",
            "designation_name",
            "salary_type_snapshot",
            "rate_snapshot",
            "overtime_rate_snapshot",
            "payable_units_snapshot",
            "policy_days_snapshot",
            "per_day_rate_snapshot",
            "present_days_snapshot",
            "absent_days_snapshot",
            "half_days_snapshot",
            "paid_leave_days_snapshot",
            "unpaid_leave_days_snapshot",
            "weekly_off_days_snapshot",
            "holiday_days_snapshot",
            "missing_attendance_days",
            "overtime_hours_snapshot",
            "prorated_base_salary",
            "attendance_deduction",
            "earned_salary",
            "base_earnings",
            "overtime_pay",
            "allowances",
            "bonuses",
            "gross_earnings",
            "deductions_total",
            "advance_recovery_total",
            "unrecovered_advance_balance",
            "slip_no",
            "net_payable",
            "paid_amount",
            "pending_amount",
            "status",
            "approved_at",
        ]
        read_only_fields = fields

    def get_designation_name(self, obj: PayrollRecord) -> str:
        if obj.employee.designation_ref_id:
            return obj.employee.designation_ref.name
        return obj.employee.designation or ""

    def get_earned_salary(self, obj: PayrollRecord) -> str:
        val = obj.earned_salary if obj.earned_salary > 0 else obj.gross_earnings
        return str(val)

    def get_slip_no(self, obj: PayrollRecord) -> str:
        if obj.slip_no:
            return obj.slip_no
        return (
            f"SLIP-{obj.payroll_period.year}{obj.payroll_period.month:02d}"
            f"-{obj.employee.employee_code}"
        )


class RecordPaymentInputSerializer(serializers.Serializer):
    payroll_record_id = serializers.UUIDField()
    amount = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("0.01")
    )
    payment_date = serializers.DateField()
    payment_method = serializers.ChoiceField(choices=PaymentMethod.choices)
    reference_no = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    notes = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class BulkBatchItemSerializer(serializers.Serializer):
    payroll_record_id = serializers.UUIDField()
    amount = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("0.01")
    )


class BulkPaymentBatchInputSerializer(serializers.Serializer):
    payroll_period_id = serializers.UUIDField()
    payment_date = serializers.DateField()
    payment_method = serializers.ChoiceField(choices=PaymentMethod.choices)
    reference_no = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    notes = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    items = BulkBatchItemSerializer(many=True, allow_empty=False)


class SalaryPaymentSerializer(serializers.ModelSerializer):
    employee_code = serializers.CharField(source="employee.employee_code", read_only=True)
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)

    class Meta:
        model = SalaryPayment
        fields = [
            "id",
            "batch",
            "employee",
            "employee_code",
            "employee_name",
            "payment_date",
            "amount",
            "payment_method",
            "reference_no",
            "status",
            "reason",
            "created_at",
        ]
        read_only_fields = fields


class PaymentBatchSerializer(serializers.ModelSerializer):
    payment_count = serializers.SerializerMethodField()

    class Meta:
        model = PaymentBatch
        fields = [
            "id",
            "batch_no",
            "payroll_period",
            "payment_date",
            "payment_method",
            "reference_no",
            "total_amount",
            "status",
            "payment_count",
            "notes",
            "created_at",
        ]
        read_only_fields = fields

    def get_payment_count(self, obj: PaymentBatch) -> int:
        return obj.payments.count()


class EmployeeAdvanceSerializer(serializers.ModelSerializer):
    employee_code = serializers.CharField(source="employee.employee_code", read_only=True)
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    remaining_amount = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    recovery_status = serializers.CharField(read_only=True)

    class Meta:
        model = EmployeeAdvance
        fields = [
            "id",
            "advance_no",
            "employee",
            "employee_code",
            "employee_name",
            "advance_date",
            "amount",
            "recovered_amount",
            "remaining_amount",
            "payment_method",
            "reference_no",
            "reason",
            "status",
            "recovery_status",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "advance_no",
            "employee_code",
            "employee_name",
            "recovered_amount",
            "remaining_amount",
            "status",
            "recovery_status",
            "created_at",
        ]


class RecordAdvanceInputSerializer(serializers.Serializer):
    employee = serializers.UUIDField()
    advance_date = serializers.DateField()
    amount = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("0.01")
    )
    payment_method = serializers.ChoiceField(
        choices=PaymentMethod.choices, default=PaymentMethod.CASH
    )
    reference_no = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class ReportUploadQueueSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReportUploadQueue
        fields = [
            "id",
            "category",
            "folder_path",
            "file_name",
            "mime_type",
            "size_bytes",
            "status",
            "retry_count",
            "last_error",
            "reference_period",
            "created_at",
        ]
        read_only_fields = fields
