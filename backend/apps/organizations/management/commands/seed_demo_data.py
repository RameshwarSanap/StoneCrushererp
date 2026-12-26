"""OPTIONAL synthetic demo data seeder (strictly disabled in production)."""
import os
from datetime import date
from decimal import Decimal

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import Role, RoleCode, User, UserPlantRole
from apps.attendance.models import Attendance, AttendanceStatus
from apps.employees.models import Employee, SalaryType
from apps.employees.services import add_salary_rate
from apps.finance.services import seed_default_accounts
from apps.fleet.models import Driver, Vehicle, VehicleType
from apps.fuel.models import FuelTank, FuelTxnType
from apps.fuel.services import record_fuel_transaction
from apps.inventory.models import Material, MovementType, StorageLocation
from apps.inventory.services import apply_stock_movement, seed_default_materials
from apps.organizations.models import Organization, OrganizationSettings, Plant
from apps.sales.models import Customer


class Command(BaseCommand):
    help = "Create clearly labeled SYNTHETIC demo data for local evaluation only."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--allow-demo",
            action="store_true",
            help="Explicit confirmation that this environment is NOT production.",
        )

    def handle(self, *args: object, **options: object) -> None:
        if os.environ.get("DJANGO_ENV", "development").lower() == "production":
            raise CommandError("Refusing to seed synthetic demo data in production.")
        if not options.get("allow_demo"):
            raise CommandError("Pass --allow-demo to confirm loading synthetic demo data.")

        demo_password = os.environ.get("DEMO_USER_PASSWORD")
        if not demo_password or len(demo_password) < 12:
            raise CommandError("Set DEMO_USER_PASSWORD (>= 12 chars) in environment first.")

        call_command("seed_rbac")
        roles = {r.code: r for r in Role.objects.all()}

        with transaction.atomic():
            org, _ = Organization.objects.get_or_create(
                slug="demo-sahyadri-crushers",
                defaults={"name": "[DEMO] Sahyadri Crushers Pvt Ltd"},
            )
            OrganizationSettings.objects.get_or_create(organization=org)
            plant, _ = Plant.objects.get_or_create(
                organization=org,
                code="DEMO-P1",
                defaults={"name": "[DEMO] Pune Main Crusher", "city": "Pune"},
            )
            seed_default_accounts(org)
            seed_default_materials(org)

            owner, created = User.objects.get_or_create(
                email="demo.owner@example.invalid",
                defaults={
                    "full_name": "[DEMO] Plant Owner",
                    "organization": org,
                },
            )
            if created:
                owner.set_password(demo_password)
                owner.save(update_fields=["password"])
            UserPlantRole.objects.get_or_create(
                user=owner, plant=plant, role=roles[RoleCode.OWNER]
            )

            emp, _ = Employee.objects.get_or_create(
                organization=org,
                employee_code="DEMO-EMP-001",
                defaults={
                    "plant": plant,
                    "full_name": "[DEMO] Rajesh Patil",
                    "designation": "Crusher Operator",
                    "employment_type": "daily_wage",
                    "salary_type": SalaryType.DAILY_WAGE,
                    "joining_date": date(2026, 1, 1),
                },
            )
            if not emp.salary_rates.exists():
                add_salary_rate(
                    employee=emp,
                    rate_type=SalaryType.DAILY_WAGE,
                    rate_amount=Decimal("500.00"),
                    effective_from=date(2026, 1, 1),
                    reason="Synthetic demo wage",
                    actor=owner,
                )
            Attendance.objects.get_or_create(
                employee=emp,
                attendance_date=date.today(),
                defaults={
                    "organization": org,
                    "plant": plant,
                    "status": AttendanceStatus.PRESENT,
                    "payable_units": Decimal("1.00"),
                },
            )

            Vehicle.objects.get_or_create(
                organization=org,
                registration_no="DEMO-MH12-0001",
                defaults={
                    "plant": plant,
                    "vehicle_type": VehicleType.DUMPER,
                    "odometer_km": Decimal("12000.000"),
                },
            )
            Driver.objects.get_or_create(
                organization=org,
                driver_code="DEMO-DRV-01",
                defaults={"plant": plant, "full_name": "[DEMO] Anil Shinde"},
            )
            tank, _ = FuelTank.objects.get_or_create(
                plant=plant,
                code="DEMO-TANK",
                defaults={
                    "organization": org,
                    "name": "[DEMO] Main Diesel Tank",
                    "capacity_l": Decimal("5000.000"),
                },
            )
            if tank.current_level_l == 0:
                record_fuel_transaction(
                    txn_date=date.today(),
                    txn_type=FuelTxnType.TANK_PURCHASE,
                    tank=tank,
                    quantity_litres=Decimal("1000.000"),
                    price_per_litre=Decimal("95.0000"),
                    idempotency_key="demo-initial-fuel-fill",
                    actor=owner,
                )

            yard, _ = StorageLocation.objects.get_or_create(
                plant=plant,
                code="DEMO-YARD",
                defaults={"organization": org, "name": "[DEMO] Stock Yard"},
            )
            agg20 = Material.objects.get(organization=org, code="AGG-20")
            if not agg20.movements.filter(storage_location=yard).exists():
                apply_stock_movement(
                    storage_location=yard,
                    material=agg20,
                    movement_type=MovementType.OPENING,
                    quantity_delta=Decimal("100.000"),
                    actor=owner,
                    reason="Synthetic demo opening stock",
                )
            Customer.objects.get_or_create(
                organization=org,
                code="DEMO-CUST-01",
                defaults={"name": "[DEMO] Sample Infra Co"},
            )

        self.stdout.write(self.style.SUCCESS("Synthetic [DEMO] dataset loaded successfully."))
