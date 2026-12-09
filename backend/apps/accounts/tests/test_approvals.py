"""Manager PINs, lockout and approval tokens (M9, D4)."""

import datetime as dt
from typing import Any

import pytest
from django.contrib.auth.hashers import make_password
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Approval, User
from apps.accounts.tests.conftest import PASSWORD, UserFactory, login_client
from apps.store.models import AuditLog

APPROVALS = "/api/approvals"
PIN = "4321"


def with_pin(user: User, pin: str = PIN) -> User:
    user.pin_hash = make_password(pin)
    user.save(update_fields=["pin_hash"])
    return user


@pytest.fixture
def manager(make_user: UserFactory) -> User:
    return with_pin(make_user("manager"))


@pytest.fixture
def cashier(make_user: UserFactory) -> User:
    return make_user("cashier")


@pytest.fixture
def cashier_client(cashier: User) -> APIClient:
    return login_client(cashier)


def discount_request(approver: User, pin: str = PIN, **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "approver": approver.pk,
        "pin": pin,
        "action": "discount_above_limit",
        "product": 7,
        "qty": "2",
        "discount": {"kind": "percent", "value": "10", "reason": "Damaged box"},
    }
    body.update(overrides)
    return body


# Setting and resetting PINs


@pytest.mark.django_db
def test_manager_sets_own_pin_with_password(manager):
    c = login_client(manager)
    resp = c.post("/api/auth/pin", {"password": PASSWORD, "pin": "123456"}, format="json")
    assert resp.status_code == 204, resp.content
    manager.refresh_from_db()
    assert manager.pin_hash and manager.pin_hash != "123456"  # hashed
    assert c.get("/api/auth/me").json()["has_pin"] is True
    row = AuditLog.objects.get(action="user.pin_set")
    assert row.actor == manager and "123456" not in str(row.before) + str(row.after)


@pytest.mark.django_db
def test_owner_sets_own_pin(owner):
    resp = login_client(owner).post(
        "/api/auth/pin", {"password": PASSWORD, "pin": "2468"}, format="json"
    )
    assert resp.status_code == 204


@pytest.mark.django_db
def test_setting_pin_needs_the_right_password(manager):
    resp = login_client(manager).post(
        "/api/auth/pin", {"password": "wrong", "pin": "1234"}, format="json"
    )
    assert resp.status_code == 400
    assert "password" in resp.json()


@pytest.mark.django_db
@pytest.mark.parametrize("pin", ["123", "1234567", "12a4", " 1234", ""])
def test_pin_is_four_to_six_digits(manager, pin):
    resp = login_client(manager).post(
        "/api/auth/pin", {"password": PASSWORD, "pin": pin}, format="json"
    )
    assert resp.status_code == 400
    assert "pin" in resp.json()


@pytest.mark.django_db
def test_cashier_cannot_set_a_pin(cashier_client):
    resp = cashier_client.post("/api/auth/pin", {"password": PASSWORD, "pin": "1234"})
    assert resp.status_code == 403


@pytest.mark.django_db
def test_owner_resets_a_pin_and_lifts_the_lock(owner_client, manager):
    manager.pin_locked_until = timezone.now() + dt.timedelta(minutes=10)
    manager.save(update_fields=["pin_locked_until"])
    assert owner_client.post(f"/api/users/{manager.pk}/reset-pin").status_code == 204
    manager.refresh_from_db()
    assert manager.pin_hash == "" and manager.pin_locked_until is None
    row = AuditLog.objects.get(action="user.pin_reset")
    assert row.before == {"pin": "[set]", "locked": True}
    assert owner_client.get(f"/api/users/{manager.pk}").json()["has_pin"] is False


@pytest.mark.django_db
def test_only_an_owner_resets_a_pin(make_user, manager):
    admin = make_user("manager", permission_grants=["manage_users"])
    resp = login_client(admin).post(f"/api/users/{manager.pk}/reset-pin")
    assert resp.status_code == 403
    manager.refresh_from_db()
    assert manager.pin_hash


# Granting approvals


@pytest.mark.django_db
def test_valid_pin_issues_a_single_use_token(cashier_client, cashier, manager):
    resp = cashier_client.post(APPROVALS, discount_request(manager), format="json")
    assert resp.status_code == 201, resp.content
    body = resp.json()
    assert body["action"] == "discount_above_limit"
    assert body["approver"] == manager.pk and body["approver_username"] == manager.username
    approval = Approval.objects.get()
    assert approval.requester == cashier and approval.approver == manager
    assert approval.used_at is None
    assert approval.token_hash != body["token"]  # only the hash is stored
    assert approval.payload == {
        "product": 7,
        "qty": "2.000",
        "sale_total": None,
        "price_tier": "retail",
        "kind": "percent",
        "value": "10.00",
        "reason": "Damaged box",
    }
    row = AuditLog.objects.get(action="approval.grant")
    assert (row.actor, row.approver) == (cashier, manager)


@pytest.mark.django_db
def test_wrong_pin_is_refused(cashier_client, manager):
    resp = cashier_client.post(APPROVALS, discount_request(manager, pin="0000"), format="json")
    assert resp.status_code == 403
    assert "Wrong PIN" in resp.json()["detail"]
    assert not Approval.objects.exists()
    assert AuditLog.objects.filter(action="approval.pin_failed").count() == 1  # kept


@pytest.mark.django_db
def test_pin_from_user_without_approve_is_refused(cashier_client, make_user):
    other = with_pin(make_user("manager", permission_revokes=["approve"]))
    resp = cashier_client.post(APPROVALS, discount_request(other), format="json")
    assert resp.status_code == 403
    assert "cannot approve" in resp.json()["detail"]


@pytest.mark.django_db
def test_approver_needs_the_actions_own_permission(cashier_client, make_user):
    other = with_pin(make_user("manager", permission_revokes=["price_override"]))
    body = discount_request(
        other,
        action="price_override",
        discount=None,
        price_override={"unit_price": "900", "reason": "Price match"},
    )
    assert cashier_client.post(APPROVALS, body, format="json").status_code == 403


@pytest.mark.django_db
def test_approver_without_a_pin_is_refused(cashier_client, make_user):
    other = make_user("manager")
    resp = cashier_client.post(APPROVALS, discount_request(other), format="json")
    assert resp.status_code == 403
    assert "has not set a PIN" in resp.json()["detail"]


@pytest.mark.django_db
def test_nobody_approves_their_own_request(manager):
    resp = login_client(manager).post(APPROVALS, discount_request(manager), format="json")
    assert resp.status_code == 403


@pytest.mark.django_db
def test_inactive_approver_is_refused(cashier_client, manager):
    manager.is_active = False
    manager.save(update_fields=["is_active"])
    assert (
        cashier_client.post(APPROVALS, discount_request(manager), format="json").status_code == 403
    )


@pytest.mark.django_db
@pytest.mark.parametrize(
    "overrides",
    [
        {"discount": None},
        {"action": "price_override"},  # no price_override given
        {"discount": {"kind": "percent", "value": "101", "reason": "x"}},
        {"discount": {"kind": "amount", "value": "10.50", "reason": "x"}},
        {"discount": {"kind": "percent", "value": "10", "reason": ""}},
        {
            "action": "price_override",
            "product": None,
            "discount": None,
            "price_override": {"unit_price": "900", "reason": "x"},
        },
        {"qty": None},  # a line approval names the qty
        {"product": None, "qty": None},  # a sale discount names the sale total
        {"sale_total": "5000"},  # not both
    ],
)
def test_approval_request_must_describe_what_is_approved(cashier_client, manager, overrides):
    resp = cashier_client.post(APPROVALS, discount_request(manager, **overrides), format="json")
    assert resp.status_code == 400, resp.content
    assert not AuditLog.objects.filter(action="approval.pin_failed").exists()


@pytest.mark.django_db
def test_approvers_lists_users_with_a_pin_and_what_they_approve(cashier_client, owner, manager):
    with_pin(owner)
    rows = cashier_client.get("/api/approvers").json()
    every = [
        "discount_above_limit",
        "price_override",
        "void_sale",
        "register_variance",
        "stock_adjust",
    ]
    assert {r["username"]: r["actions"] for r in rows} == {
        owner.username: every,
        manager.username: every,
    }


def void_request(approver: User, **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "approver": approver.pk,
        "pin": PIN,
        "action": "void_sale",
        "void": {"sale": 12, "reason": " Wrong item "},
    }
    body.update(overrides)
    return body


@pytest.mark.django_db
def test_void_approval_names_the_sale_and_reason(cashier_client, cashier, manager):
    resp = cashier_client.post(APPROVALS, void_request(manager), format="json")
    assert resp.status_code == 201, resp.content
    assert resp.json()["action"] == "void_sale"
    approval = Approval.objects.get()
    assert (approval.requester, approval.approver) == (cashier, manager)
    assert approval.payload == {"sale": 12, "reason": "Wrong item"}


@pytest.mark.django_db
@pytest.mark.parametrize(
    "overrides",
    [
        {"void": None},
        {"void": {"sale": 12, "reason": ""}},
        {"void": {"reason": "x"}},
        {"product": 7, "qty": "1"},
        {"sale_total": "5000"},
        {"discount": {"kind": "percent", "value": "10", "reason": "x"}},
        {
            "action": "discount_above_limit",
            "sale_total": "5000",
            "discount": {"kind": "percent", "value": "10", "reason": "x"},
        },  # void with a discount
    ],
)
def test_void_approval_request_must_describe_only_the_void(cashier_client, manager, overrides):
    resp = cashier_client.post(APPROVALS, void_request(manager, **overrides), format="json")
    assert resp.status_code == 400, resp.content
    assert not Approval.objects.exists()


@pytest.mark.django_db
def test_void_approver_needs_void_sale(cashier_client, make_user):
    approver = with_pin(make_user("manager", permission_revokes=["void_sale"]))
    resp = cashier_client.post(APPROVALS, void_request(approver), format="json")
    assert resp.status_code == 403
    assert resp.json()["detail"] == f"{approver.username} cannot approve a void sale."


# Lockout


def fail(c: APIClient, manager: User, times: int) -> list[int]:
    return [
        c.post(APPROVALS, discount_request(manager, pin="0000"), format="json").status_code
        for _ in range(times)
    ]


@pytest.mark.django_db
def test_five_wrong_pins_in_five_minutes_lock_for_fifteen(cashier_client, manager):
    assert fail(cashier_client, manager, 5) == [403, 403, 403, 403, 429]
    manager.refresh_from_db()
    assert manager.pin_locked_until is not None
    locked_for = manager.pin_locked_until - timezone.now()
    assert dt.timedelta(minutes=14) < locked_for <= dt.timedelta(minutes=15)
    # Even the right PIN is refused while locked, and says until when.
    resp = cashier_client.post(APPROVALS, discount_request(manager), format="json")
    assert resp.status_code == 429
    assert 0 < int(resp["Retry-After"]) <= 900
    assert "locked" in resp.json()["detail"]
    assert AuditLog.objects.filter(action="approval.pin_locked").count() == 1


@pytest.mark.django_db
def test_lock_ends_after_fifteen_minutes(cashier_client, manager):
    fail(cashier_client, manager, 5)
    # Fifteen minutes pass.
    User.objects.filter(pk=manager.pk).update(
        pin_locked_until=timezone.now() - dt.timedelta(seconds=1)
    )
    resp = cashier_client.post(APPROVALS, discount_request(manager), format="json")
    assert resp.status_code == 201
    # The failures before the lock no longer count: one more wrong PIN does not relock.
    assert fail(cashier_client, manager, 1) == [403]


@pytest.mark.django_db
def test_wrong_pins_older_than_five_minutes_do_not_count(cashier_client, manager):
    fail(cashier_client, manager, 4)
    AuditLog.objects.filter(action="approval.pin_failed").update(
        created_at=timezone.now() - dt.timedelta(minutes=6)
    )
    assert fail(cashier_client, manager, 4) == [403] * 4
    manager.refresh_from_db()
    assert manager.pin_locked_until is None


@pytest.mark.django_db
def test_lockout_is_per_manager(cashier_client, manager, make_user):
    other = with_pin(make_user("manager"))
    fail(cashier_client, manager, 5)
    resp = cashier_client.post(APPROVALS, discount_request(other), format="json")
    assert resp.status_code == 201


@pytest.mark.django_db
def test_new_pin_lifts_the_lock_and_restarts_the_count(cashier_client, manager):
    fail(cashier_client, manager, 5)
    resp = login_client(manager).post(
        "/api/auth/pin", {"password": PASSWORD, "pin": "8642"}, format="json"
    )
    assert resp.status_code == 204
    assert fail(cashier_client, manager, 1) == [403]
    ok = cashier_client.post(APPROVALS, discount_request(manager, pin="8642"), format="json")
    assert ok.status_code == 201
