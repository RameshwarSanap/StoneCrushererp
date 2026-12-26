from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.middleware.csrf import get_token
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle
from rest_framework.views import APIView
from rest_framework.viewsets import ModelViewSet, ReadOnlyModelViewSet

from apps.audit.services import log_audit_event
from apps.organizations.models import Plant

from .models import Role, User, UserPlantRole
from .permissions import IsActiveOrgUser, IsOrgOwner, RequiresRecentReauth
from .serializers import (
    AssignRoleSerializer,
    CreateUserSerializer,
    CurrentUserSerializer,
    LoginSerializer,
    ManagedUserSerializer,
    MFAVerifySerializer,
    PasswordChangeSerializer,
    ReauthSerializer,
    RoleSerializer,
    UserPlantRoleSerializer,
)
from .services import (
    AuthenticationFailedError,
    assign_user_plant_role,
    change_user_password,
    confirm_mfa_setup,
    disable_mfa,
    initiate_login,
    perform_logout,
    reauthenticate_user,
    revoke_user_plant_role,
    start_mfa_setup,
    verify_mfa_login_challenge,
)


class LoginRateThrottle(AnonRateThrottle):
    scope = "login"


class MFARateThrottle(AnonRateThrottle):
    scope = "login"


class CSRFView(APIView):
    permission_classes = [AllowAny]

    def get(self, request: Request) -> Response:
        return Response({"csrf_token": get_token(request)})


class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [LoginRateThrottle]

    def post(self, request: Request) -> Response:
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = initiate_login(
                request=request,
                email=serializer.validated_data["email"],
                password=serializer.validated_data["password"],
            )
        except AuthenticationFailedError as exc:
            return Response(
                {
                    "error": {
                        "code": "invalid_credentials",
                        "message": str(exc),
                        "details": {},
                        "request_id": getattr(request, "request_id", None),
                    }
                },
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if result["mfa_required"]:
            return Response({"mfa_required": True}, status=status.HTTP_200_OK)

        return Response(
            {"mfa_required": False, "user": CurrentUserSerializer(result["user"]).data},
            status=status.HTTP_200_OK,
        )


class MFALoginVerifyView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [MFARateThrottle]

    def post(self, request: Request) -> Response:
        serializer = MFAVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            user = verify_mfa_login_challenge(
                request=request,
                code=serializer.validated_data["code"],
            )
        except AuthenticationFailedError as exc:
            return Response(
                {
                    "error": {
                        "code": "invalid_mfa_code",
                        "message": str(exc),
                        "details": {},
                        "request_id": getattr(request, "request_id", None),
                    }
                },
                status=status.HTTP_401_UNAUTHORIZED,
            )
        return Response({"user": CurrentUserSerializer(user).data}, status=status.HTTP_200_OK)


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        perform_logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        return Response(CurrentUserSerializer(request.user).data)


class ReauthView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [UserRateThrottle]

    def post(self, request: Request) -> Response:
        serializer = ReauthSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            reauthenticate_user(
                request=request,
                user=request.user,  # type: ignore[arg-type]
                password=serializer.validated_data["password"],
                mfa_code=serializer.validated_data.get("mfa_code", ""),
            )
        except AuthenticationFailedError as exc:
            return Response(
                {
                    "error": {
                        "code": "reauth_failed",
                        "message": str(exc),
                        "details": {},
                        "request_id": getattr(request, "request_id", None),
                    }
                },
                status=status.HTTP_401_UNAUTHORIZED,
            )
        return Response({"reauthenticated": True})


class PasswordChangeView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        serializer = PasswordChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            change_user_password(
                request=request,
                user=request.user,  # type: ignore[arg-type]
                current_password=serializer.validated_data["current_password"],
                new_password=serializer.validated_data["new_password"],
            )
        except AuthenticationFailedError as exc:
            return Response(
                {
                    "error": {
                        "code": "invalid_password",
                        "message": str(exc),
                        "details": {},
                        "request_id": getattr(request, "request_id", None),
                    }
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response({"status": "password_updated"})


class MFASetupView(APIView):
    permission_classes = [IsAuthenticated, RequiresRecentReauth]

    def post(self, request: Request) -> Response:
        payload = start_mfa_setup(user=request.user)  # type: ignore[arg-type]
        return Response(payload)


class MFAConfirmView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        serializer = MFAVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            recovery_codes = confirm_mfa_setup(
                request=request,
                user=request.user,  # type: ignore[arg-type]
                code=serializer.validated_data["code"],
            )
        except (AuthenticationFailedError, DjangoValidationError) as exc:
            raise ValidationError(str(exc)) from exc
        return Response({"mfa_enabled": True, "recovery_codes": recovery_codes})


class MFADisableView(APIView):
    permission_classes = [IsAuthenticated, RequiresRecentReauth]

    def post(self, request: Request) -> Response:
        disable_mfa(request=request, user=request.user)  # type: ignore[arg-type]
        return Response({"mfa_enabled": False})


class RoleViewSet(ReadOnlyModelViewSet):
    permission_classes = [IsActiveOrgUser]
    serializer_class = RoleSerializer
    queryset = Role.objects.prefetch_related("permissions").all()
    pagination_class = None


class UserViewSet(ModelViewSet):
    """Owner-only user administration scoped strictly to the Owner's organization."""

    permission_classes = [IsOrgOwner]
    serializer_class = ManagedUserSerializer
    search_fields = ["email", "full_name"]
    filterset_fields = ["is_active", "mfa_enabled"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        return (
            User.objects.filter(
                organization_id=self.request.user.organization_id,  # type: ignore[union-attr]
                is_superuser=False,
            )
            .prefetch_related("plant_roles__plant", "plant_roles__role")
            .order_by("full_name", "email")
        )

    def get_object(self):
        try:
            return super().get_object()
        except Exception as exc:
            raise NotFound("User not found.") from exc

    def create(self, request: Request, *args: object, **kwargs: object) -> Response:
        serializer = CreateUserSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        actor = request.user
        with transaction.atomic():
            new_user = User.objects.create_user(
                email=serializer.validated_data["email"],
                password=serializer.validated_data["password"],
                full_name=serializer.validated_data["full_name"],
                organization_id=actor.organization_id,  # type: ignore[union-attr]
                is_staff=False,
                is_superuser=False,
            )
            log_audit_event(
                action="user.created",
                entity_type="user",
                entity_id=str(new_user.pk),
                actor=actor,
                organization=actor.organization,  # type: ignore[union-attr]
                new_values={"email": new_user.email, "full_name": new_user.full_name},
                request=request,
            )
            plant_id = serializer.validated_data.get("plant_id")
            role_code = serializer.validated_data.get("role_code")
            if plant_id and role_code:
                plant = Plant.objects.get(
                    pk=plant_id,
                    organization_id=actor.organization_id,  # type: ignore[union-attr]
                )
                assign_user_plant_role(
                    request=request,
                    actor=actor,  # type: ignore[arg-type]
                    target_user=new_user,
                    plant=plant,
                    role_code=role_code,
                )
        return Response(ManagedUserSerializer(new_user).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def deactivate(self, request: Request, pk: str | None = None) -> Response:
        target = self.get_object()
        if target.pk == request.user.pk:
            raise ValidationError("You cannot deactivate your own account.")
        target.is_active = False
        target.save(update_fields=["is_active", "updated_at"])
        log_audit_event(
            action="user.deactivated",
            entity_type="user",
            entity_id=str(target.pk),
            actor=request.user,
            organization=request.user.organization,  # type: ignore[union-attr]
            request=request,
        )
        return Response(ManagedUserSerializer(target).data)

    @action(
        detail=True,
        methods=["post"],
        url_path="roles",
        permission_classes=[IsOrgOwner, RequiresRecentReauth],
    )
    def assign_role(self, request: Request, pk: str | None = None) -> Response:
        target = self.get_object()
        serializer = AssignRoleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        plant = Plant.objects.filter(
            pk=serializer.validated_data["plant_id"],
            organization_id=request.user.organization_id,  # type: ignore[union-attr]
            is_active=True,
        ).first()
        if plant is None:
            raise NotFound("Plant not found.")
        try:
            assignment = assign_user_plant_role(
                request=request,
                actor=request.user,  # type: ignore[arg-type]
                target_user=target,
                plant=plant,
                role_code=serializer.validated_data["role_code"],
            )
        except (DjangoPermissionDenied, DjangoValidationError) as exc:
            raise PermissionDenied(str(exc)) from exc
        return Response(UserPlantRoleSerializer(assignment).data, status=status.HTTP_201_CREATED)

    @action(
        detail=True,
        methods=["delete"],
        url_path=r"roles/(?P<assignment_id>[0-9a-f-]+)",
        permission_classes=[IsOrgOwner, RequiresRecentReauth],
    )
    def revoke_role(
        self, request: Request, pk: str | None = None, assignment_id: str | None = None
    ) -> Response:
        target = self.get_object()
        assignment = UserPlantRole.objects.select_related("plant", "role").filter(
            pk=assignment_id,
            user=target,
            is_active=True,
        ).first()
        if assignment is None:
            raise NotFound("Role assignment not found.")
        revoke_user_plant_role(
            request=request,
            actor=request.user,  # type: ignore[arg-type]
            assignment=assignment,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)
