from rest_framework import serializers

from .models import Organization, OrganizationSettings, Plant


class OrganizationSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = Organization
        fields = ["id", "name", "slug", "currency_code", "timezone", "is_active"]
        read_only_fields = fields


class OrganizationSettingsSerializer(serializers.ModelSerializer):
    organization_name = serializers.CharField(source="organization.name", read_only=True)

    class Meta:
        model = OrganizationSettings
        fields = [
            "id",
            "organization_name",
            "payable_day_policy",
            "default_payable_days",
            "payroll_policy_confirmed",
            "weekly_off_paid",
            "paid_holiday_paid",
            "paid_leave_paid",
            "unpaid_leave_deducted",
            "half_day_deduction_factor",
            "prorate_mid_month_join",
            "prorate_mid_month_exit",
            "salary_rounding_mode",
            "google_drive_salary_slips_enabled",
            "allow_unverified_driver_assignment",
            "mfa_required_for_admin",
            "allow_future_attendance",
            "high_value_expense_threshold",
            "high_value_payroll_threshold",
            "low_stock_alert_enabled",
            "reauth_window_seconds",
            "updated_at",
        ]
        read_only_fields = ["id", "organization_name", "updated_at"]


class PlantSerializer(serializers.ModelSerializer):
    class Meta:
        model = Plant
        fields = [
            "id",
            "code",
            "name",
            "city",
            "state",
            "address",
            "timezone",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "is_active", "created_at", "updated_at"]

    def validate_code(self, value: str) -> str:
        return value.strip().upper()
