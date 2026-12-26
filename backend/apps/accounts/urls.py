from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    CSRFView,
    LoginView,
    LogoutView,
    MeView,
    MFAConfirmView,
    MFADisableView,
    MFALoginVerifyView,
    MFASetupView,
    PasswordChangeView,
    ReauthView,
    RoleViewSet,
    UserViewSet,
)

router = DefaultRouter()
router.register("users", UserViewSet, basename="user")
router.register("roles", RoleViewSet, basename="role")

urlpatterns = [
    path("auth/csrf/", CSRFView.as_view(), name="auth-csrf"),
    path("auth/login/", LoginView.as_view(), name="auth-login"),
    path("auth/mfa/login-verify/", MFALoginVerifyView.as_view(), name="auth-mfa-login-verify"),
    path("auth/logout/", LogoutView.as_view(), name="auth-logout"),
    path("auth/me/", MeView.as_view(), name="auth-me"),
    path("auth/reauthenticate/", ReauthView.as_view(), name="auth-reauth"),
    path("auth/password-change/", PasswordChangeView.as_view(), name="auth-password-change"),
    path("auth/mfa/setup/", MFASetupView.as_view(), name="auth-mfa-setup"),
    path("auth/mfa/confirm/", MFAConfirmView.as_view(), name="auth-mfa-confirm"),
    path("auth/mfa/disable/", MFADisableView.as_view(), name="auth-mfa-disable"),
    path("", include(router.urls)),
]
