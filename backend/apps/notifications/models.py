"""Deduplicated, role-filtered in-app notifications."""
from django.conf import settings
from django.db import models

from common.models import UUIDModel


class NotificationSeverity(models.TextChoices):
    INFO = "info", "Info"
    WARNING = "warning", "Warning"
    CRITICAL = "critical", "Critical"


class Notification(UUIDModel):
    organization = models.ForeignKey(
        "organizations.Organization", on_delete=models.CASCADE, related_name="notifications"
    )
    plant = models.ForeignKey(
        "organizations.Plant",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="notifications",
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications"
    )
    category = models.CharField(max_length=40, db_index=True)
    severity = models.CharField(
        max_length=16, choices=NotificationSeverity.choices, default=NotificationSeverity.WARNING
    )
    is_financial = models.BooleanField(default=False, db_index=True)
    title = models.CharField(max_length=160)
    message = models.TextField()
    entity_type = models.CharField(max_length=48, blank=True, default="")
    entity_id = models.CharField(max_length=64, blank=True, default="")
    dedupe_key = models.CharField(max_length=160)
    is_read = models.BooleanField(default=False, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "notifications"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["recipient", "dedupe_key"], name="uniq_notif_recipient_dedupe"
            ),
        ]
        indexes = [
            models.Index(
                fields=["recipient", "is_read", "-created_at"], name="idx_notif_rec_read_ts"
            ),
        ]
