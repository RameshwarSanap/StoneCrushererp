from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import ReadOnlyModelViewSet

from apps.accounts.permissions import IsActiveOrgUser, require_permission
from apps.accounts.selectors import user_has_permission

from .models import Notification
from .services import scan_and_generate_alerts


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = [
            "id",
            "category",
            "severity",
            "is_financial",
            "title",
            "message",
            "entity_type",
            "entity_id",
            "is_read",
            "read_at",
            "created_at",
        ]
        read_only_fields = fields


class NotificationViewSet(ReadOnlyModelViewSet):
    serializer_class = NotificationSerializer
    filterset_fields = ["is_read", "severity", "category"]

    def get_permissions(self):
        if self.action == "scan":
            return [require_permission("plants.manage")()]
        return [IsActiveOrgUser()]

    def get_queryset(self):
        user = self.request.user
        qs = Notification.objects.filter(
            organization_id=user.organization_id,  # type: ignore[union-attr]
            recipient=user,
        )
        # Defense-in-depth: never expose financial alerts to unauthorized roles
        if not user_has_permission(user, "notifications.finance"):  # type: ignore[arg-type]
            qs = qs.filter(is_financial=False)
        return qs

    @action(detail=True, methods=["post"])
    def read(self, request: Request, pk: str | None = None) -> Response:
        notif = self.get_object()
        notif.is_read = True
        notif.read_at = timezone.now()
        notif.save(update_fields=["is_read", "read_at"])
        return Response(NotificationSerializer(notif).data)

    @action(detail=False, methods=["post"], url_path="read-all")
    def read_all(self, request: Request) -> Response:
        updated = self.get_queryset().filter(is_read=False).update(
            is_read=True, read_at=timezone.now()
        )
        return Response({"marked_read": updated})

    @action(detail=False, methods=["post"])
    def scan(self, request: Request) -> Response:
        created = scan_and_generate_alerts(request.user.organization)  # type: ignore[union-attr]
        return Response({"created": created})
