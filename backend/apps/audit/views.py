from django_filters import rest_framework as filters
from rest_framework import serializers
from rest_framework.viewsets import ReadOnlyModelViewSet

from apps.accounts.permissions import require_permission

from .models import AuditLog


class AuditLogSerializer(serializers.ModelSerializer):
    actor_email = serializers.CharField(source="actor.email", read_only=True, default=None)
    actor_name = serializers.CharField(source="actor.full_name", read_only=True, default=None)
    plant_code = serializers.CharField(source="plant.code", read_only=True, default=None)

    class Meta:
        model = AuditLog
        fields = [
            "id",
            "action",
            "entity_type",
            "entity_id",
            "actor_email",
            "actor_name",
            "plant_code",
            "request_id",
            "ip_address",
            "previous_values",
            "new_values",
            "reason",
            "created_at",
        ]
        read_only_fields = fields


class AuditLogFilter(filters.FilterSet):
    date_from = filters.IsoDateTimeFilter(field_name="created_at", lookup_expr="gte")
    date_to = filters.IsoDateTimeFilter(field_name="created_at", lookup_expr="lte")

    class Meta:
        model = AuditLog
        fields = ["action", "entity_type", "entity_id", "date_from", "date_to"]


class AuditLogViewSet(ReadOnlyModelViewSet):
    permission_classes = [require_permission("audit.view")]
    serializer_class = AuditLogSerializer
    filterset_class = AuditLogFilter
    search_fields = ["action", "entity_type", "entity_id", "actor__email", "reason"]
    ordering_fields = ["created_at", "action"]

    def get_queryset(self):
        return (
            AuditLog.objects.select_related("actor", "plant")
            .filter(organization_id=self.request.user.organization_id)  # type: ignore[union-attr]
            .order_by("-created_at")
        )
