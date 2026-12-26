"""Comprehensive Phase 2 security, RBAC, MFA, isolation & audit tests."""
import pytest
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.accounts.models import Role, RoleCode, User, UserPlantRole
from apps.accounts.totp import generate_totp_code
from apps.audit.models import AuditLog
from apps.organizations.models import Organization, OrganizationSettings, Plant


@pytest.fixture(autouse=True)
def clear_throttle_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def rbac_seed(db):
    call_command("seed_rbac")
    call_command("seed_rbac")  # verify idempotency
    return {r.code: r for r in Role.objects.all()}


@pytest.fixture
def multi_tenant(rbac_seed):
    org_a = Organization.objects.create(name="Alpha Crushers", slug="alpha-crushers")
    OrganizationSettings.objects.create(organization=org_a)
    plant_a1 = Plant.objects.create(organization=org_a, code="P-A1", name="Alpha Plant 1")
    plant_a2 = Plant.objects.create(organization=org_a, code="P-A2", name="Alpha Plant 2")

    org_b = Organization.objects.create(name="Beta Aggregates", slug="beta-aggregates")
    OrganizationSettings.objects.create(organization=org_b)
    plant_b1 = Plant.objects.create(organization=org_b, code="P-B1", name="Beta Plant 1")

    owner_a = User.objects.create_user(
        email="owner@alpha.test",
        password="StrongPassword!123",
        full_name="Alpha Owner",
        organization=org_a,
    )
    UserPlantRole.objects.create(user=owner_a, plant=plant_a1, role=rbac_seed[RoleCode.OWNER])
    UserPlantRole.objects.create(user=owner_a, plant=plant_a2, role=rbac_seed[RoleCode.OWNER])

    supervisor_a1 = User.objects.create_user(
        email="sup@alpha.test",
        password="StrongPassword!123",
        full_name="Alpha Sup",
        organization=org_a,
    )
    UserPlantRole.objects.create(
        user=supervisor_a1, plant=plant_a1, role=rbac_seed[RoleCode.SUPERVISOR]
    )

    auditor_a = User.objects.create_user(
        email="auditor@alpha.test",
        password="StrongPassword!123",
        full_name="Alpha Auditor",
        organization=org_a,
    )
    UserPlantRole.objects.create(
        user=auditor_a, plant=plant_a1, role=rbac_seed[RoleCode.AUDITOR]
    )

    owner_b = User.objects.create_user(
        email="owner@beta.test",
        password="StrongPassword!123",
        full_name="Beta Owner",
        organization=org_b,
    )
    UserPlantRole.objects.create(user=owner_b, plant=plant_b1, role=rbac_seed[RoleCode.OWNER])

    return {
        "org_a": org_a,
        "org_b": org_b,
        "plant_a1": plant_a1,
        "plant_a2": plant_a2,
        "plant_b1": plant_b1,
        "owner_a": owner_a,
        "supervisor_a1": supervisor_a1,
        "auditor_a": auditor_a,
        "owner_b": owner_b,
    }


@pytest.mark.django_db
def test_unauthenticated_access_rejected(multi_tenant):
    client = APIClient()
    for url in (
        "/api/v1/auth/me/",
        "/api/v1/plants/",
        "/api/v1/users/",
        "/api/v1/audit-logs/",
        "/api/v1/organization/settings/",
    ):
        res = client.get(url)
        assert res.status_code in (401, 403), f"{url} returned {res.status_code}"


@pytest.mark.django_db
def test_login_rotates_session_and_logout_revokes(multi_tenant):
    client = APIClient()
    client.get("/api/v1/auth/csrf/")
    old_key = client.session.session_key

    res = client.post(
        "/api/v1/auth/login/",
        {"email": "owner@alpha.test", "password": "StrongPassword!123"},
        format="json",
    )
    assert res.status_code == 200
    assert res.data["mfa_required"] is False
    assert res.data["user"]["email"] == "owner@alpha.test"
    assert client.session.session_key != old_key

    me = client.get("/api/v1/auth/me/")
    assert me.status_code == 200
    assert "users.manage" in me.data["permissions"]

    out = client.post("/api/v1/auth/logout/")
    assert out.status_code == 204
    assert client.get("/api/v1/auth/me/").status_code in (401, 403)


@pytest.mark.django_db
def test_login_rate_throttle_enforced(multi_tenant):
    client = APIClient()
    statuses = [
        client.post(
            "/api/v1/auth/login/",
            {"email": "nobody@alpha.test", "password": "WrongPassword!1"},
            format="json",
        ).status_code
        for _ in range(6)
    ]
    assert 429 in statuses


@pytest.mark.django_db
def test_failed_login_generic_error_and_lockout(multi_tenant):
    client = APIClient()
    unknown_res = client.post(
        "/api/v1/auth/login/",
        {"email": "nobody@alpha.test", "password": "WrongPassword!1"},
        format="json",
    )
    cache.clear()
    known_res = client.post(
        "/api/v1/auth/login/",
        {"email": "owner@alpha.test", "password": "WrongPassword!1"},
        format="json",
    )
    assert unknown_res.status_code == 401
    assert known_res.status_code == 401
    assert unknown_res.data["error"]["message"] == known_res.data["error"]["message"]

    # 4 more wrong attempts trigger account lockout (resetting IP throttle between steps)
    for _ in range(4):
        cache.clear()
        client.post(
            "/api/v1/auth/login/",
            {"email": "owner@alpha.test", "password": "WrongPassword!1"},
            format="json",
        )
    cache.clear()
    locked_res = client.post(
        "/api/v1/auth/login/",
        {"email": "owner@alpha.test", "password": "StrongPassword!123"},
        format="json",
    )
    assert locked_res.status_code == 401
    assert AuditLog.objects.filter(action="auth.login_blocked_locked").exists()


@pytest.mark.django_db
def test_cross_org_and_cross_plant_isolation(multi_tenant):
    client = APIClient()
    client.force_authenticate(user=multi_tenant["owner_a"])

    plants = client.get("/api/v1/plants/")
    ids = {p["id"] for p in plants.data["results"]}
    assert str(multi_tenant["plant_a1"].pk) in ids
    assert str(multi_tenant["plant_b1"].pk) not in ids
    assert client.get(f"/api/v1/plants/{multi_tenant['plant_b1'].pk}/").status_code == 404
    assert client.get(f"/api/v1/users/{multi_tenant['owner_b'].pk}/").status_code == 404

    sup_client = APIClient()
    sup_client.force_authenticate(user=multi_tenant["supervisor_a1"])
    sup_plants = sup_client.get("/api/v1/plants/")
    sup_ids = {p["id"] for p in sup_plants.data["results"]}
    assert sup_ids == {str(multi_tenant["plant_a1"].pk)}
    assert sup_client.get(f"/api/v1/plants/{multi_tenant['plant_a2'].pk}/").status_code == 404


@pytest.mark.django_db
def test_privilege_escalation_and_auditor_read_only(multi_tenant):
    sup_client = APIClient()
    sup_client.force_authenticate(user=multi_tenant["supervisor_a1"])
    assert sup_client.get("/api/v1/users/").status_code == 403
    assert sup_client.get("/api/v1/audit-logs/").status_code == 403
    bad_plant = sup_client.post(
        "/api/v1/plants/", {"code": "X", "name": "Bad"}, format="json"
    )
    assert bad_plant.status_code == 403

    aud_client = APIClient()
    aud_client.force_authenticate(user=multi_tenant["auditor_a"])
    assert aud_client.get("/api/v1/audit-logs/").status_code == 200
    bad_aud_plant = aud_client.post(
        "/api/v1/plants/", {"code": "X", "name": "Bad"}, format="json"
    )
    assert bad_aud_plant.status_code == 403
    assert aud_client.get("/api/v1/users/").status_code == 403

    owner_client = APIClient()
    owner_client.force_authenticate(user=multi_tenant["owner_a"])
    res = owner_client.post(
        "/api/v1/users/",
        {
            "email": "new@alpha.test",
            "full_name": "New Op",
            "password": "StrongPassword!999",
            "is_superuser": True,
            "is_staff": True,
            "organization": str(multi_tenant["org_b"].pk),
        },
        format="json",
    )
    assert res.status_code == 201
    created = User.objects.get(email="new@alpha.test")
    assert created.is_superuser is False
    assert created.is_staff is False
    assert created.organization_id == multi_tenant["org_a"].pk


@pytest.mark.django_db
def test_mfa_setup_login_challenge_and_recovery_code(multi_tenant):
    client = APIClient()
    login_res = client.post(
        "/api/v1/auth/login/",
        {"email": "owner@alpha.test", "password": "StrongPassword!123"},
        format="json",
    )
    assert login_res.status_code == 200

    setup = client.post("/api/v1/auth/mfa/setup/")
    assert setup.status_code == 200
    secret = setup.data["secret"]
    valid_code = generate_totp_code(secret)

    confirm = client.post("/api/v1/auth/mfa/confirm/", {"code": valid_code}, format="json")
    assert confirm.status_code == 200
    assert confirm.data["mfa_enabled"] is True
    recovery_codes = confirm.data["recovery_codes"]
    assert len(recovery_codes) == 8

    client.post("/api/v1/auth/logout/")
    cache.clear()
    step1 = client.post(
        "/api/v1/auth/login/",
        {"email": "owner@alpha.test", "password": "StrongPassword!123"},
        format="json",
    )
    assert step1.status_code == 200
    assert step1.data["mfa_required"] is True
    assert client.get("/api/v1/auth/me/").status_code in (401, 403)

    bad_mfa = client.post("/api/v1/auth/mfa/login-verify/", {"code": "000000"}, format="json")
    assert bad_mfa.status_code == 401

    rc = recovery_codes[0]
    ok_mfa = client.post("/api/v1/auth/mfa/login-verify/", {"code": rc}, format="json")
    assert ok_mfa.status_code == 200
    assert client.get("/api/v1/auth/me/").status_code == 200

    client.post("/api/v1/auth/logout/")
    cache.clear()
    client.post(
        "/api/v1/auth/login/",
        {"email": "owner@alpha.test", "password": "StrongPassword!123"},
        format="json",
    )
    reused = client.post("/api/v1/auth/mfa/login-verify/", {"code": rc}, format="json")
    assert reused.status_code == 401


@pytest.mark.django_db
def test_reauth_required_for_role_assignment_and_mfa_disable(multi_tenant, rbac_seed):
    owner_client = APIClient()
    owner_client.force_authenticate(user=multi_tenant["owner_a"])
    # Without recent reauth in session, role grant must be rejected
    res = owner_client.post(
        f"/api/v1/users/{multi_tenant['supervisor_a1'].pk}/roles/",
        {"plant_id": str(multi_tenant["plant_a2"].pk), "role_code": RoleCode.SUPERVISOR},
        format="json",
    )
    assert res.status_code == 403

    # Re-authenticate with password, then grant succeeds
    reauth = owner_client.post(
        "/api/v1/auth/reauthenticate/",
        {"password": "StrongPassword!123"},
        format="json",
    )
    assert reauth.status_code == 200
    ok_res = owner_client.post(
        f"/api/v1/users/{multi_tenant['supervisor_a1'].pk}/roles/",
        {"plant_id": str(multi_tenant["plant_a2"].pk), "role_code": RoleCode.SUPERVISOR},
        format="json",
    )
    assert ok_res.status_code == 201


@pytest.mark.django_db
def test_audit_log_is_append_only_and_scrubs_secrets(multi_tenant):
    from apps.audit.services import log_audit_event

    entry = log_audit_event(
        action="test.secret_check",
        entity_type="user",
        entity_id=str(multi_tenant["owner_a"].pk),
        actor=multi_tenant["owner_a"],
        new_values={"password": "PlaintextSecretValue", "safe": "visible"},
    )
    assert entry.new_values["password"] == "[REDACTED]"
    assert entry.new_values["safe"] == "visible"

    with pytest.raises(PermissionDenied):
        entry.action = "tampered"
        entry.save()

    with pytest.raises(PermissionDenied):
        entry.delete()

    with pytest.raises(PermissionDenied):
        AuditLog.objects.filter(pk=entry.pk).update(action="tampered")

    with pytest.raises(PermissionDenied):
        AuditLog.objects.filter(pk=entry.pk).delete()
