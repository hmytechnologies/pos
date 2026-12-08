import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.store.models import AuditLog

from .conftest import PASSWORD, UserFactory, login_client

pytestmark = pytest.mark.django_db

NEW = {"username": "amina", "password": "s3cure-Passw0rd!", "role": "cashier"}


def test_owner_creates_user_who_can_sign_in(owner_client: APIClient):
    response = owner_client.post("/api/users", NEW, format="json")
    assert response.status_code == 201
    assert "password" not in response.json()
    fresh = APIClient()
    login = fresh.post(
        "/api/auth/login",
        {"identifier": "amina", "password": NEW["password"]},
        format="json",
    )
    assert login.status_code == 200


def test_cashier_gets_403_on_owner_only_apis(make_user: UserFactory, owner: User):
    c = login_client(make_user("cashier"))
    assert c.get("/api/users").status_code == 403
    assert c.post("/api/users", NEW, format="json").status_code == 403
    assert c.patch(f"/api/users/{owner.pk}", {"role": "cashier"}, format="json").status_code == 403
    assert c.post(f"/api/users/{owner.pk}/deactivate").status_code == 403
    assert c.post(f"/api/users/{owner.pk}/reset-password", {"password": "x"}).status_code == 403


def test_anonymous_gets_401(client: APIClient):
    assert client.get("/api/users").status_code == 401


def test_create_writes_audit_row_without_password(owner_client: APIClient, owner: User):
    owner_client.post("/api/users", NEW, format="json")
    row = AuditLog.objects.get(action="user.create")
    assert row.actor == owner
    assert row.before is None and row.after["username"] == "amina"
    assert "password" not in str(row.after)


@pytest.mark.parametrize(
    ("payload", "field"),
    [
        ({**NEW, "username": "BOSS"}, "username"),
        ({**NEW, "phone": "+255700000001"}, "phone"),
        ({**NEW, "phone": "12"}, "phone"),
        ({**NEW, "password": "123"}, "password"),
        ({**NEW, "role": "wizard"}, "role"),
        ({**NEW, "permission_grants": ["fly"]}, "permission_grants"),
        (
            {**NEW, "permission_grants": ["void_sale"], "permission_revokes": ["void_sale"]},
            "permission_revokes",
        ),
    ],
)
def test_create_validation_errors_are_field_errors(
    owner_client: APIClient, payload: dict, field: str
):
    response = owner_client.post("/api/users", payload, format="json")
    assert response.status_code == 400
    assert field in response.json()


def test_blank_phone_is_stored_as_null_so_many_users_can_have_none(owner_client: APIClient):
    for name in ("a1", "a2"):
        r = owner_client.post("/api/users", {**NEW, "username": name, "phone": ""}, format="json")
        assert r.status_code == 201
        assert r.json()["phone"] is None


def test_deactivate_and_reactivate(owner_client: APIClient, make_user: UserFactory):
    cashier = make_user("cashier")
    r = owner_client.post(f"/api/users/{cashier.pk}/deactivate")
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert (
        APIClient()
        .post("/api/auth/login", {"identifier": cashier.username, "password": PASSWORD})
        .status_code
        == 400
    )
    assert owner_client.post(f"/api/users/{cashier.pk}/activate").json()["is_active"] is True
    row = AuditLog.objects.get(action="user.deactivate")
    assert row.before["is_active"] is True and row.after["is_active"] is False
    assert AuditLog.objects.filter(action="user.activate").exists()


def test_password_reset_stops_old_password_and_ends_sessions(
    owner_client: APIClient, make_user: UserFactory
):
    cashier = make_user("cashier")
    session = login_client(cashier)
    r = owner_client.post(
        f"/api/users/{cashier.pk}/reset-password", {"password": "brand-new-Passw0rd"}
    )
    assert r.status_code == 204
    fresh = APIClient()
    old = fresh.post("/api/auth/login", {"identifier": cashier.username, "password": PASSWORD})
    assert old.status_code == 400
    new = fresh.post(
        "/api/auth/login", {"identifier": cashier.username, "password": "brand-new-Passw0rd"}
    )
    assert new.status_code == 200
    assert session.get("/api/auth/me").status_code == 401
    row = AuditLog.objects.get(action="user.password_reset")
    assert "brand-new" not in str(row.after) and "pbkdf2" not in str(row.before)


def test_reset_password_enforces_strength(owner_client: APIClient, make_user: UserFactory):
    cashier = make_user("cashier")
    r = owner_client.post(f"/api/users/{cashier.pk}/reset-password", {"password": "1234"})
    assert r.status_code == 400 and "password" in r.json()


def test_role_change_is_audited_with_before_and_after(
    owner_client: APIClient, make_user: UserFactory
):
    cashier = make_user("cashier")
    r = owner_client.patch(f"/api/users/{cashier.pk}", {"role": "manager"}, format="json")
    assert r.status_code == 200
    row = AuditLog.objects.get(action="user.role_change")
    assert row.before["role"] == "cashier" and row.after["role"] == "manager"


def test_noop_update_writes_no_audit_row(owner_client: APIClient, make_user: UserFactory):
    cashier = make_user("cashier")
    owner_client.patch(f"/api/users/{cashier.pk}", {"role": "cashier"}, format="json")
    assert not AuditLog.objects.exists()


def test_last_active_owner_cannot_be_deactivated_or_demoted(owner_client: APIClient, owner: User):
    assert owner_client.post(f"/api/users/{owner.pk}/deactivate").status_code == 400
    r = owner_client.patch(f"/api/users/{owner.pk}", {"role": "manager"}, format="json")
    assert r.status_code == 400
    owner.refresh_from_db()
    assert owner.is_active and owner.role == "owner"


def test_owner_can_be_demoted_when_another_active_owner_exists(
    owner_client: APIClient, owner: User, make_user: UserFactory
):
    make_user("owner")
    assert owner_client.post(f"/api/users/{owner.pk}/deactivate").status_code == 200


def test_inactive_second_owner_does_not_count(
    owner_client: APIClient, owner: User, make_user: UserFactory
):
    make_user("owner", is_active=False)
    assert owner_client.post(f"/api/users/{owner.pk}/deactivate").status_code == 400


def test_unknown_user_is_404(owner_client: APIClient):
    assert owner_client.get("/api/users/99999").status_code == 404
    assert owner_client.post("/api/users/99999/deactivate").status_code == 404


def test_effective_permissions_in_user_payload(owner_client: APIClient, make_user: UserFactory):
    u = make_user("cashier", permission_grants=["void_sale"])
    data = owner_client.get(f"/api/users/{u.pk}").json()
    assert data["effective_permissions"] == ["resume_held", "void_sale"]


def test_deactivation_ends_sessions_even_after_reactivation(  # noqa: PLR0913
    owner_client: APIClient, make_user: UserFactory
):
    cashier = make_user("cashier")
    old = login_client(cashier)
    owner_client.post(f"/api/users/{cashier.pk}/deactivate")
    owner_client.post(f"/api/users/{cashier.pk}/activate")
    assert old.get("/api/auth/me").status_code == 401


def test_revoking_manage_users_from_last_admin_is_refused(owner_client: APIClient, owner: User):
    r = owner_client.patch(
        f"/api/users/{owner.pk}", {"permission_revokes": ["manage_users"]}, format="json"
    )
    assert r.status_code == 400


def test_manager_with_manage_users_cannot_escalate(make_user: UserFactory, owner: User):
    mgr = make_user("manager", permission_grants=["manage_users"])
    c = login_client(mgr)
    assert c.patch(f"/api/users/{mgr.pk}", {"role": "owner"}, format="json").status_code == 403
    assert (
        c.post(f"/api/users/{owner.pk}/reset-password", {"password": "Xy-12345678"}).status_code
        == 403
    )
    assert c.post(f"/api/users/{owner.pk}/deactivate").status_code == 403
    other = make_user("cashier")
    r = c.patch(f"/api/users/{other.pk}", {"permission_grants": ["manage_users"]}, format="json")
    assert r.status_code == 403
    assert c.post("/api/users", {**NEW, "role": "owner"}, format="json").status_code == 403


def test_username_cannot_equal_a_phone_number(owner_client: APIClient):
    r = owner_client.post("/api/users", {**NEW, "username": "+255700000001"}, format="json")
    assert r.status_code == 400 and "username" in r.json()
    r = owner_client.post("/api/users", {**NEW, "phone": "BOSS"}, format="json")
    assert r.status_code == 400


@pytest.mark.django_db(transaction=True)
def test_two_owners_cannot_deactivate_each_other_concurrently(make_user: UserFactory):
    import threading

    from django.db import connection
    from rest_framework.exceptions import PermissionDenied, ValidationError

    from apps.accounts import services

    a = make_user("owner")
    b = make_user("owner")
    barrier = threading.Barrier(2)
    results: list[str] = []

    def run(actor: User, target: User) -> None:
        try:
            barrier.wait()
            services.set_active(actor, target, False)
            results.append("ok")
        except (ValidationError, PermissionDenied):
            # last-owner rule, or the actor was deactivated by the other request first
            results.append("refused")
        finally:
            connection.close()

    threads = [threading.Thread(target=run, args=(a, b)), threading.Thread(target=run, args=(b, a))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["ok", "refused"]
    assert User.objects.filter(role="owner", is_active=True).count() == 1


def test_create_owner_command_normalises_phone(db: None, monkeypatch: pytest.MonkeyPatch):
    from django.core.management import call_command

    monkeypatch.setenv("POS_OWNER_PASSWORD", "demo-Owner-pass1")
    call_command("create_owner", username="mama", phone="+255 700-000-777")
    user = User.objects.get(username="mama")
    assert user.phone == "+255700000777"
    row = AuditLog.objects.get(action="user.create")
    assert row.after["username"] == "mama"
    c = APIClient()
    ok = c.post(
        "/api/auth/login", {"identifier": "+255 700 000 777", "password": "demo-Owner-pass1"}
    )
    assert ok.status_code == 200


def test_owner_cannot_drop_last_owner_manage_users(make_user: UserFactory, owner: User):
    """Owner hands manage_users to a manager, then drops it: nobody could fix the owner."""
    make_user("manager", permission_grants=["manage_users"])
    c = login_client(owner)
    r = c.patch(f"/api/users/{owner.pk}", {"permission_revokes": ["manage_users"]}, format="json")
    assert r.status_code == 400
    assert "owner" in str(r.json())
    second = make_user("owner")
    ok = c.patch(f"/api/users/{owner.pk}", {"permission_revokes": ["manage_users"]}, format="json")
    assert ok.status_code == 200
    assert login_client(second).get("/api/users").status_code == 200


def test_manager_cannot_change_own_permissions(make_user: UserFactory, owner: User):
    mgr = make_user("manager", permission_grants=["manage_users"], permission_revokes=["void_sale"])
    c = login_client(mgr)
    bodies: list[dict[str, object]] = [
        {"permission_grants": ["manage_users", "manage_settings"]},
        {"permission_revokes": []},
        {"role": "cashier"},
    ]
    for body in bodies:
        assert c.patch(f"/api/users/{mgr.pk}", body, format="json").status_code == 403, body
    mgr.refresh_from_db()
    assert mgr.permission_revokes == ["void_sale"]
    assert (
        c.patch(f"/api/users/{mgr.pk}", {"phone": "0777111222"}, format="json").status_code == 200
    )


def test_manager_cannot_give_others_more_than_they_hold(make_user: UserFactory, owner: User):
    mgr = make_user("manager", permission_grants=["manage_users"], permission_revokes=["void_sale"])
    c = login_client(mgr)
    cashier = make_user("cashier")
    for body in (
        {"permission_grants": ["manage_settings"]},
        {"permission_grants": ["void_sale"]},
        {"role": "manager"},  # manager defaults include void_sale, which mgr lacks
    ):
        r = c.patch(f"/api/users/{cashier.pk}", body, format="json")
        assert r.status_code == 403, body
    new = {"username": "newmgr", "password": "Xy-12345678", "role": "manager"}
    assert c.post("/api/users", new, format="json").status_code == 403
    granted = c.patch(f"/api/users/{cashier.pk}", {"permission_grants": ["approve"]}, format="json")
    assert granted.status_code == 200
    # Lifting a revoke the owner set is a grant too.
    held = make_user("cashier", permission_revokes=["resume_held"])
    blocked = make_user("manager", permission_revokes=["void_sale"])
    assert (
        c.patch(f"/api/users/{held.pk}", {"permission_revokes": []}, format="json").status_code
        == 200
    )
    assert (
        c.patch(f"/api/users/{blocked.pk}", {"permission_revokes": []}, format="json").status_code
        == 403
    )
    # Editing a user who already holds more is fine as long as nothing is added.
    rich = make_user("cashier", permission_grants=["manage_settings"])
    assert (
        c.patch(f"/api/users/{rich.pk}", {"phone": "0777333444"}, format="json").status_code == 200
    )


def test_manager_cannot_reactivate_user_holding_more(make_user: UserFactory, owner: User):
    mgr = make_user("manager", permission_grants=["manage_users"])
    rich = make_user("cashier", permission_grants=["manage_settings"], is_active=False)
    plain = make_user("cashier", is_active=False)
    c = login_client(mgr)
    assert c.post(f"/api/users/{rich.pk}/activate").status_code == 403
    assert c.post(f"/api/users/{plain.pk}/activate").status_code == 200


def test_deactivated_actor_is_refused_inside_the_transaction(make_user: UserFactory, owner: User):
    from rest_framework.exceptions import PermissionDenied

    from apps.accounts import services

    mgr = make_user("manager", permission_grants=["manage_users"])
    target = make_user("cashier")
    stale = User.objects.get(pk=mgr.pk)  # what the request authenticated with
    User.objects.filter(pk=mgr.pk).update(is_active=False)
    with pytest.raises(PermissionDenied):
        services.reset_password(stale, target, "Xy-12345678")
    with pytest.raises(PermissionDenied):
        services.update_user(stale, target, phone="0777555666")


def test_partial_grant_cannot_overlap_stored_revoke(
    make_user: UserFactory, owner_client: APIClient
):
    mgr = make_user("manager", permission_revokes=["void_sale"])
    r = owner_client.patch(
        f"/api/users/{mgr.pk}", {"permission_grants": ["void_sale"]}, format="json"
    )
    assert r.status_code == 400 and "permission_revokes" in r.json()


def test_owner_resetting_own_password_stays_signed_in(owner: User, owner_client: APIClient):
    r = owner_client.post(f"/api/users/{owner.pk}/reset-password", {"password": "Xy-87654321"})
    assert r.status_code == 204
    assert owner_client.get("/api/auth/me").status_code == 200


@pytest.mark.parametrize("name", ["0777-123-456", "+255777123456", "0777 123 456"])
def test_phone_shaped_username_rejected(owner_client: APIClient, name: str):
    r = owner_client.post(
        "/api/users",
        {"username": name, "password": "Xy-12345678", "role": "cashier"},
        format="json",
    )
    assert r.status_code == 400 and "username" in r.json()
