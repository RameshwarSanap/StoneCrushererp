"""Vehicle, Driver, Assignment, and Trip models."""
from decimal import Decimal

from django.db import models
from django.db.models import F, Q

from apps.organizations.models import PlantScopedModel
from common.constants import QTY_DECIMAL_PLACES, QTY_MAX_DIGITS
from common.models import SoftDeactivatableModel


class VehicleType(models.TextChoices):
    TRUCK = "truck", "Truck"
    DUMPER = "dumper", "Dumper"
    JCB = "jcb", "JCB"
    EXCAVATOR = "excavator", "Excavator"
    LOADER = "loader", "Loader"
    TRACTOR = "tractor", "Tractor"
    OTHER = "other", "Other"


class VehicleStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    UNDER_MAINTENANCE = "under_maintenance", "Under Maintenance"
    INACTIVE = "inactive", "Inactive"


class FuelType(models.TextChoices):
    DIESEL = "diesel", "Diesel"
    PETROL = "petrol", "Petrol"
    ELECTRIC = "electric", "Electric"


class Vehicle(PlantScopedModel, SoftDeactivatableModel):
    registration_no = models.CharField(max_length=32)
    vehicle_type = models.CharField(max_length=20, choices=VehicleType.choices)
    manufacturer = models.CharField(max_length=80, blank=True, default="")
    model_name = models.CharField(max_length=80, blank=True, default="")
    fuel_type = models.CharField(max_length=16, choices=FuelType.choices, default=FuelType.DIESEL)
    tank_capacity_l = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES, default=Decimal("0.000")
    )
    odometer_km = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES, default=Decimal("0.000")
    )
    engine_hours = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES, default=Decimal("0.000")
    )
    status = models.CharField(
        max_length=24, choices=VehicleStatus.choices, default=VehicleStatus.ACTIVE, db_index=True
    )
    insurance_expiry = models.DateField(null=True, blank=True)
    permit_expiry = models.DateField(null=True, blank=True)
    next_service_date = models.DateField(null=True, blank=True)
    next_service_hours = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES, null=True, blank=True
    )

    class Meta:
        db_table = "vehicles"
        ordering = ["registration_no"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "registration_no"], name="uniq_vehicle_org_reg"
            ),
            models.CheckConstraint(condition=Q(tank_capacity_l__gte=0), name="veh_tank_non_neg"),
            models.CheckConstraint(condition=Q(odometer_km__gte=0), name="veh_odo_non_neg"),
            models.CheckConstraint(condition=Q(engine_hours__gte=0), name="veh_hrs_non_neg"),
        ]
        indexes = [models.Index(fields=["plant", "status"], name="idx_veh_plant_status")]

    def __str__(self) -> str:
        return f"{self.registration_no} ({self.vehicle_type})"


class Driver(PlantScopedModel, SoftDeactivatableModel):
    """Fleet driver reference linked 1:1 to authoritative Employee master.

    Preserves all historical DriverAssignment, VehicleTrip, FuelTransaction,
    and Dispatch foreign keys without data loss. Name, mobile, and active state
    are synchronized automatically from `employee` whenever linked.
    """

    employee = models.OneToOneField(
        "employees.Employee",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="fleet_driver",
    )
    driver_code = models.CharField(max_length=32)
    full_name = models.CharField(max_length=160)
    mobile_number = models.CharField(max_length=20, blank=True, default="")
    licence_number = models.CharField(max_length=64, blank=True, default="")
    licence_expiry = models.DateField(null=True, blank=True, db_index=True)
    status = models.CharField(max_length=20, default="active", db_index=True)

    class Meta:
        db_table = "drivers"
        ordering = ["driver_code"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "driver_code"], name="uniq_driver_org_code"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.driver_code} — {self.full_name}"


class DriverAssignment(PlantScopedModel):
    vehicle = models.ForeignKey(
        Vehicle, on_delete=models.PROTECT, related_name="driver_assignments"
    )
    driver = models.ForeignKey(Driver, on_delete=models.PROTECT, related_name="assignments")
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    is_exclusive = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "driver_assignments"
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__isnull=True) | Q(end_date__gte=F("start_date")),
                name="drv_assign_valid_range",
            ),
        ]


class VehicleTrip(PlantScopedModel):
    trip_no = models.CharField(max_length=48)
    vehicle = models.ForeignKey(Vehicle, on_delete=models.PROTECT, related_name="trips")
    driver = models.ForeignKey(
        Driver, on_delete=models.PROTECT, null=True, blank=True, related_name="trips"
    )
    trip_date = models.DateField(db_index=True)
    origin = models.CharField(max_length=120, blank=True, default="")
    destination = models.CharField(max_length=120, blank=True, default="")
    start_odometer = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES, default=Decimal("0.000")
    )
    end_odometer = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES, default=Decimal("0.000")
    )
    distance_km = models.DecimalField(
        max_digits=QTY_MAX_DIGITS, decimal_places=QTY_DECIMAL_PLACES, default=Decimal("0.000")
    )
    notes = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "vehicle_trips"
        ordering = ["-trip_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "trip_no"], name="uniq_trip_org_no"),
            models.CheckConstraint(condition=Q(distance_km__gte=0), name="trip_distance_non_neg"),
        ]
