from decimal import Decimal

from rest_framework import serializers

from .models import Attendance, AttendanceCorrectionRequest, AttendanceStatus


class AttendanceSerializer(serializers.ModelSerializer):
    employee_code = serializers.CharField(source="employee.employee_code", read_only=True)
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    plant_code = serializers.CharField(source="plant.code", read_only=True)

    class Meta:
        model = Attendance
        fields = [
            "id",
            "employee",
            "employee_code",
            "employee_name",
            "plant",
            "plant_code",
            "attendance_date",
            "status",
            "payable_units",
            "overtime_hours",
            "notes",
            "is_locked",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "employee_code",
            "employee_name",
            "plant",
            "plant_code",
            "payable_units",
            "is_locked",
            "created_at",
            "updated_at",
        ]


class BulkAttendanceEntrySerializer(serializers.Serializer):
    employee_id = serializers.UUIDField()
    status = serializers.ChoiceField(choices=AttendanceStatus.choices)
    overtime_hours = serializers.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0.00"),
        max_value=Decimal("16.00"),
        default=Decimal("0.00"),
    )
    notes = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class BulkAttendanceSerializer(serializers.Serializer):
    plant = serializers.UUIDField()
    attendance_date = serializers.DateField()
    entries = BulkAttendanceEntrySerializer(many=True, allow_empty=False)


class AttendanceCorrectionSerializer(serializers.ModelSerializer):
    employee_code = serializers.CharField(
        source="attendance.employee.employee_code", read_only=True
    )
    employee_name = serializers.CharField(source="attendance.employee.full_name", read_only=True)
    attendance_date = serializers.DateField(source="attendance.attendance_date", read_only=True)
    current_status = serializers.CharField(source="attendance.status", read_only=True)
    requested_by_email = serializers.CharField(source="requested_by.email", read_only=True)

    class Meta:
        model = AttendanceCorrectionRequest
        fields = [
            "id",
            "attendance",
            "employee_code",
            "employee_name",
            "attendance_date",
            "current_status",
            "requested_status",
            "requested_overtime_hours",
            "reason",
            "status",
            "requested_by_email",
            "review_note",
            "reviewed_at",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "employee_code",
            "employee_name",
            "attendance_date",
            "current_status",
            "status",
            "requested_by_email",
            "review_note",
            "reviewed_at",
            "created_at",
        ]
