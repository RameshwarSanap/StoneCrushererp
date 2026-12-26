"""Custom User, RBAC, MFA Recovery Code, and LoginAttempt models."""
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from common.models import SoftDeactivatableModel, TimestampedModel, UUIDModel


class RoleCode(models.TextChoices):
    OWNER = "owner", "Owner"
    PLANT_MANAGER = "plant_manager", "Plant Manager"
    ACCOUNTANT = "accountant", "Accountant"
    SUPERVISOR = "supervisor", "Supervisor"
    DATA_ENTRY = "data_entry", "Data Entry Operator"
    AUDITOR = "auditor", "Auditor / Read-Only"


class UserManager(BaseUserManager["User"]):
    def create_user(
        self,
        email: str,
        password: str | None = None,
        full_name: str = "",
        **extra_fields: object,
    ) -> "User":
        if not email:
            raise ValueError("Email address is required.")
        normalized_email = self.normalize_email(email).strip().lower()
        user = self.model(email=normalized_email, full_name=full_name.strip(), **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(
        self,
        email: str,
        password: str,
        full_name: str = "Technical Superuser",
        **extra_fields: object,
    ) -> "User":
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        return self.create_user(email=email, password=password, full_name=full_name, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin, UUIDModel):
    """Primary user identity.

    Technical superuser (`is_superuser=True`) is separated from ordinary
    business roles (`UserPlantRole`).
    """

    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="users",
    )
    email = models.EmailField(max_length=254, unique=True)
    full_name = models.CharField(max_length=160)
    is_active = models.BooleanField(default=True, db_index=True)
    is_staff = models.BooleanField(default=False)
    mfa_enabled = models.BooleanField(default=False)
    mfa_secret = models.CharField(max_length=128, blank=True, default="")
    mfa_pending_secret = models.CharField(max_length=128, blank=True, default="")
    failed_login_attempts = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    password_changed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    class Meta:
        db_table = "users"
        ordering = ["full_name", "email"]
        constraints = [
            models.UniqueConstraint(Lower("email"), name="uniq_user_email_lower"),
            models.CheckConstraint(condition=~Q(email=""), name="user_email_not_empty"),
        ]
        indexes = [
            models.Index(fields=["organization", "is_active"], name="idx_user_org_active"),
        ]

    def save(self, *args: object, **kwargs: object) -> None:
        self.email = (self.email or "").strip().lower()
        super().save(*args, **kwargs)  # type: ignore[arg-type]

    def __str__(self) -> str:
        return f"{self.full_name} <{self.email}>"


class MFARecoveryCode(UUIDModel):
    """Hashed single-use MFA recovery codes (plaintext never stored)."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="mfa_recovery_codes")
    code_hash = models.CharField(max_length=256)
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "mfa_recovery_codes"
        indexes = [models.Index(fields=["user", "used_at"], name="idx_mfa_recovery_user_used")]


class AppPermission(UUIDModel):
    """Granular business permission code catalog."""

    code = models.CharField(max_length=80, unique=True)
    module = models.CharField(max_length=40, db_index=True)
    description = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "app_permissions"
        ordering = ["module", "code"]

    def __str__(self) -> str:
        return self.code


class Role(UUIDModel):
    """Business role aligned with docs/04-rbac-permission-matrix.md."""

    code = models.CharField(max_length=32, unique=True, choices=RoleCode.choices)
    name = models.CharField(max_length=80)
    description = models.CharField(max_length=255, blank=True, default="")
    is_system = models.BooleanField(default=True)
    permissions = models.ManyToManyField(
        AppPermission,
        through="RolePermission",
        related_name="roles",
    )

    class Meta:
        db_table = "roles"
        ordering = ["code"]

    def __str__(self) -> str:
        return self.name


class RolePermission(models.Model):
    role = models.ForeignKey(Role, on_delete=models.CASCADE)
    permission = models.ForeignKey(AppPermission, on_delete=models.CASCADE)

    class Meta:
        db_table = "role_permissions"
        constraints = [
            models.UniqueConstraint(
                fields=["role", "permission"], name="uniq_role_permission_pair"
            ),
        ]


class UserPlantRole(UUIDModel, TimestampedModel, SoftDeactivatableModel):
    """Scoped role grant tying a User to a specific Plant (or org-wide for Owners via plants)."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="plant_roles")
    plant = models.ForeignKey(
        "organizations.Plant",
        on_delete=models.PROTECT,
        related_name="user_roles",
    )
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="user_assignments")

    class Meta:
        db_table = "user_plant_roles"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "plant", "role"],
                name="uniq_user_plant_role",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "is_active"], name="idx_upr_user_active"),
            models.Index(fields=["plant", "is_active"], name="idx_upr_plant_active"),
        ]

    def __str__(self) -> str:
        return f"{self.user.email} @ {self.plant.code} ({self.role.code})"
