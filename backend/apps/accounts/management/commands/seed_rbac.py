"""Idempotent management command to seed system RBAC roles and permissions."""
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.accounts.models import AppPermission, Role, RolePermission
from apps.accounts.rbac import PERMISSION_CATALOG, ROLE_DEFINITIONS


class Command(BaseCommand):
    help = "Seed system RBAC permissions and roles idempotently."

    def handle(self, *args: object, **options: object) -> None:
        with transaction.atomic():
            perm_map: dict[str, AppPermission] = {}
            for code, module, desc in PERMISSION_CATALOG:
                perm, _ = AppPermission.objects.update_or_create(
                    code=code,
                    defaults={"module": module, "description": desc},
                )
                perm_map[code] = perm

            for role_code, (name, description, allowed_codes) in ROLE_DEFINITIONS.items():
                role, _ = Role.objects.update_or_create(
                    code=role_code,
                    defaults={"name": name, "description": description, "is_system": True},
                )
                RolePermission.objects.filter(role=role).exclude(
                    permission__code__in=allowed_codes
                ).delete()
                existing_ids = set(
                    RolePermission.objects.filter(role=role).values_list("permission_id", flat=True)
                )
                to_create = [
                    RolePermission(role=role, permission=perm_map[c])
                    for c in allowed_codes
                    if c in perm_map and perm_map[c].pk not in existing_ids
                ]
                RolePermission.objects.bulk_create(to_create)

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {len(perm_map)} permissions and {len(ROLE_DEFINITIONS)} roles."
            )
        )
