"""Safe, non-destructive data migration:
1. Seeds all 16 default structured designations per Organization.
2. Maps existing free-text Employee.designation values to Designation records
   (creating custom non-driver designations if no exact match exists).
3. Links existing fleet.Driver records to Employee ONLY on verified exact
   (organization_id, driver_code == employee_code) match — NEVER by matching
   names alone. Reports ambiguous/unmatched records for administrator review.
"""
import re

from django.db import migrations

DEFAULT_DESIGNATIONS = [
    ("driver", "Driver", "driver", True),
    ("helper", "Helper", "helper", False),
    ("crusher_operator", "Crusher Operator", "operator", False),
    ("jcb_operator", "JCB Operator", "operator", False),
    ("excavator_operator", "Excavator Operator", "operator", False),
    ("loader_operator", "Loader Operator", "operator", False),
    ("machine_operator", "Machine Operator", "operator", False),
    ("supervisor", "Supervisor", "staff", False),
    ("manager", "Manager", "staff", False),
    ("accountant", "Accountant", "staff", False),
    ("mechanic", "Mechanic", "other", False),
    ("electrician", "Electrician", "other", False),
    ("security_guard", "Security Guard", "other", False),
    ("office_staff", "Office Staff", "staff", False),
    ("labour", "Labour", "other", False),
    ("other", "Other", "other", False),
]


def _slug_code(raw: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", raw.strip().lower()).strip("_")
    return (cleaned or "other")[:48]


def forward_migrate(apps, schema_editor) -> None:
    Organization = apps.get_model("organizations", "Organization")
    Designation = apps.get_model("employees", "Designation")
    Employee = apps.get_model("employees", "Employee")
    DriverProfile = apps.get_model("employees", "DriverProfile")
    FleetDriver = apps.get_model("fleet", "Driver")

    for org in Organization.objects.all():
        by_code = {}
        by_name_lower = {}
        for code, name, category, is_driver_role in DEFAULT_DESIGNATIONS:
            desig, _ = Designation.objects.get_or_create(
                organization=org,
                code=code,
                defaults={
                    "name": name,
                    "category": category,
                    "is_driver_role": is_driver_role,
                    "is_system": True,
                    "is_active": True,
                },
            )
            by_code[code] = desig
            by_name_lower[name.lower()] = desig

        # Map existing free-text Employee.designation values safely
        for emp in Employee.objects.filter(organization=org, designation_ref__isnull=True):
            raw_text = (emp.designation or "").strip()
            if not raw_text:
                desig = by_code["other"]
            elif raw_text.lower() in by_name_lower:
                desig = by_name_lower[raw_text.lower()]
            else:
                custom_code = _slug_code(raw_text)
                desig = by_code.get(custom_code)
                if desig is None:
                    desig, _ = Designation.objects.get_or_create(
                        organization=org,
                        code=custom_code,
                        defaults={
                            "name": raw_text[:100],
                            "category": "other",
                            "is_driver_role": False,
                            "is_system": False,
                            "is_active": True,
                        },
                    )
                    by_code[custom_code] = desig
                    by_name_lower[desig.name.lower()] = desig

            emp.designation_ref = desig
            emp.designation = desig.name
            emp.save(update_fields=["designation_ref", "designation"])

        # Ensure every Employee with a Driver designation has a DriverProfile
        for emp in Employee.objects.filter(
            organization=org, designation_ref__is_driver_role=True
        ):
            DriverProfile.objects.get_or_create(
                employee=emp,
                defaults={
                    "organization": org,
                    "plant": emp.plant,
                    "verification_status": (
                        "pending_verification" if emp.is_active else "inactive"
                    ),
                    "is_active": bool(emp.is_active and emp.status == "active"),
                },
            )

        # Link existing fleet.Driver ONLY on exact verified code match (never by name alone)
        unmatched = []
        for drv in FleetDriver.objects.filter(organization=org, employee__isnull=True):
            exact_emp = Employee.objects.filter(
                organization=org, employee_code=drv.driver_code
            ).first()
            if exact_emp is None:
                unmatched.append(drv.driver_code)
                continue
            # Ensure OneToOne not already occupied
            if FleetDriver.objects.filter(employee=exact_emp).exists():
                unmatched.append(f"{drv.driver_code}(already_linked)")
                continue
            drv.employee = exact_emp
            drv.save(update_fields=["employee"])
            profile, _ = DriverProfile.objects.get_or_create(
                employee=exact_emp,
                defaults={
                    "organization": org,
                    "plant": exact_emp.plant,
                    "licence_number": drv.licence_number,
                    "licence_expiry_date": drv.licence_expiry,
                    "verification_status": (
                        "verified" if drv.licence_number else "pending_verification"
                    ),
                    "is_active": bool(drv.is_active and exact_emp.is_active),
                },
            )
            if not profile.licence_number and drv.licence_number:
                profile.licence_number = drv.licence_number
                profile.licence_expiry_date = drv.licence_expiry
                profile.save(update_fields=["licence_number", "licence_expiry_date"])

        if unmatched:
            # Non-destructive: leave unmatched records intact for admin review.
            print(
                f"[MIGRATION REVIEW] Org '{org.slug}' has unmatched/ambiguous legacy "
                f"Driver records preserved untouched: {', '.join(unmatched)}"
            )


class Migration(migrations.Migration):
    dependencies = [
        ("employees", "0002_driverprofile_employee_notes_designation_and_more"),
        ("fleet", "0002_driver_employee"),
    ]

    operations = [
        migrations.RunPython(forward_migrate, reverse_code=migrations.RunPython.noop),
    ]
