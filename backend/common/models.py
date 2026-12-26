"""Reusable abstract base models for StoneCrusher ERP domain apps."""
import uuid

from django.conf import settings
from django.db import models


class UUIDModel(models.Model):
    """Primary key as UUIDv4 for externally exposed entities.

    NOTE: UUIDs are never a substitute for object-level authorization.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    class Meta:
        abstract = True


class TimestampedModel(models.Model):
    """Timezone-aware UTC audit timestamps and actor tracking."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )

    class Meta:
        abstract = True


class SoftDeactivatableModel(models.Model):
    """Soft deactivation flag for master records (no destructive deletion)."""

    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        abstract = True
