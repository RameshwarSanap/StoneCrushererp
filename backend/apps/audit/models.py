"""Append-only AuditLog model.

Application-level immutability blocks ORM updates/deletes and bulk QuerySet
updates/deletes. For production PostgreSQL, also revoke UPDATE/DELETE/TRUNCATE
privileges on `audit_logs` from the least-privilege application role.
"""
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import models

from common.models import UUIDModel


class AppendOnlyQuerySet(models.QuerySet["AuditLog"]):
    def update(self, **kwargs: object) -> int:
        raise PermissionDenied("Audit logs are append-only and cannot be updated.")

    def delete(self) -> tuple[int, dict[str, int]]:
        raise PermissionDenied("Audit logs are append-only and cannot be deleted.")


class AppendOnlyManager(models.Manager.from_queryset(AppendOnlyQuerySet)):  # type: ignore[misc]
    pass


class AuditLog(UUIDModel):
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="audit_logs",
    )
    plant = models.ForeignKey(
        "organizations.Plant",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="audit_logs",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="audit_events",
    )
    action = models.CharField(max_length=80, db_index=True)
    entity_type = models.CharField(max_length=80, db_index=True)
    entity_id = models.CharField(max_length=128, blank=True, default="", db_index=True)
    request_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    previous_values = models.JSONField(default=dict, blank=True)
    new_values = models.JSONField(default=dict, blank=True)
    reason = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    objects = AppendOnlyManager()

    class Meta:
        db_table = "audit_logs"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["organization", "-created_at"], name="idx_audit_org_created"),
            models.Index(fields=["entity_type", "entity_id"], name="idx_audit_entity"),
        ]

    def save(self, *args: object, **kwargs: object) -> None:
        if not self._state.adding:
            raise PermissionDenied("Audit logs are append-only and cannot be modified.")
        super().save(*args, **kwargs)  # type: ignore[arg-type]

    def delete(self, *args: object, **kwargs: object) -> tuple[int, dict[str, int]]:
        raise PermissionDenied("Audit logs are append-only and cannot be deleted.")

    def __str__(self) -> str:
        return f"{self.action} ({self.entity_type}:{self.entity_id})"
