from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.tests.conftest import login_client
from apps.registers import services
from apps.registers.models import Register, RegisterSession, SessionStatus
from apps.store.models import AuditLog, Branch

OPEN = "/api/register-sessions"
CURRENT = "/api/register-sessions/current"


@pytest.fixture
def till() -> Register:
    return Register.objects.get(code="TILL1")


@pytest.fixture
def till2() -> Register:
    return Register.objects.create(branch=Branch.objects.get(), code="TILL2", name="Till 2")


@pytest.fixture
def cashier(make_user):
    return make_user("cashier")


@pytest.fixture
def cashier_client(cashier) -> APIClient:
    return login_client(cashier)


def open_(c: APIClient, register: Register, opening_float: str = "50000"):
    return c.post(OPEN, {"register": register.pk, "opening_float": opening_float}, format="json")


@pytest.mark.django_db
def test_seeded_till_is_listed(cashier_client, till):
    assert cashier_client.get("/api/registers").json() == [
        {"id": till.pk, "code": "TILL1", "name": "Till 1", "in_use": False}
    ]


@pytest.mark.django_db
def test_cashier_opens_register_with_float(cashier_client, cashier, till):
    assert cashier_client.get(CURRENT).status_code == 404  # POS unavailable until opened

    resp = open_(cashier_client, till, "50000")
    assert resp.status_code == 201, resp.content
    body = resp.json()
    assert body["opening_float"] == "50000.00"
    assert body["status"] == "open" and body["closed_at"] is None
    assert body["cashier"] == cashier.pk and body["register_code"] == "TILL1"

    session = RegisterSession.objects.get()
    assert session.cashier == cashier and session.opening_float == Decimal("50000")
    assert cashier_client.get(CURRENT).json() == body
    assert cashier_client.get("/api/registers").json()[0]["in_use"] is True
    log = AuditLog.objects.get(action="register_session.open")
    assert log.actor == cashier and log.after == {"register": "TILL1", "opening_float": "50000.00"}


@pytest.mark.django_db
def test_cashier_cannot_open_a_second_session(cashier_client, till, till2):
    assert open_(cashier_client, till).status_code == 201
    for register in (till, till2):
        resp = open_(cashier_client, register)
        assert resp.status_code == 409
        assert "already have an open session" in resp.json()["detail"]
    assert RegisterSession.objects.count() == 1


@pytest.mark.django_db
def test_till_in_use_by_another_cashier(cashier_client, make_user, till):
    assert open_(cashier_client, till).status_code == 201
    other = login_client(make_user("cashier", username="amina"))
    resp = open_(other, till)
    assert resp.status_code == 409
    assert "Till 1 is already open" in resp.json()["detail"]
    assert other.get(CURRENT).status_code == 404


@pytest.mark.django_db
def test_two_cashiers_on_two_tills(cashier_client, make_user, till, till2):
    assert open_(cashier_client, till).status_code == 201
    assert open_(login_client(make_user("manager")), till2).status_code == 201


@pytest.mark.django_db
def test_can_open_again_after_a_closed_session(cashier_client, cashier, till):
    RegisterSession.objects.create(
        register=till,
        cashier=cashier,
        opening_float=0,
        status=SessionStatus.CLOSED,
        closed_at=timezone.now(),
        expected_cash=0,
        counted_cash=0,
        variance=0,
    )
    assert open_(cashier_client, till).status_code == 201


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("opening_float", "field"),
    [("-1", "opening_float"), ("10.005", "opening_float"), ("", "opening_float")],
)
def test_bad_float_rejected(cashier_client, till, opening_float, field):
    resp = open_(cashier_client, till, opening_float)
    assert resp.status_code == 400 and field in resp.json()


@pytest.mark.django_db
def test_zero_float_allowed(cashier_client, till):
    assert open_(cashier_client, till, "0").status_code == 201


@pytest.mark.django_db
def test_inactive_or_unknown_till_rejected(cashier_client, till):
    till.is_active = False
    till.save()
    assert open_(cashier_client, till).status_code == 400
    resp = cashier_client.post(OPEN, {"register": 9999, "opening_float": "1"}, format="json")
    assert resp.status_code == 400 and "register" in resp.json()
    assert cashier_client.get("/api/registers").json() == []


@pytest.mark.django_db
def test_race_past_the_checks_is_a_conflict(cashier_client, cashier, till, till2, monkeypatch):
    """Two opens for one cashier on two tills at once: the partial unique index decides."""
    RegisterSession.objects.create(register=till, cashier=cashier, opening_float=0)
    monkeypatch.setattr(services, "current_session", lambda user: None)  # lost the race
    resp = open_(cashier_client, till2)
    assert resp.status_code == 409
    assert RegisterSession.objects.count() == 1


@pytest.mark.django_db
def test_database_allows_one_open_session_per_cashier_and_per_till(cashier, make_user, till, till2):
    RegisterSession.objects.create(register=till, cashier=cashier, opening_float=0)
    with pytest.raises(IntegrityError), transaction.atomic():
        RegisterSession.objects.create(register=till2, cashier=cashier, opening_float=0)
    with pytest.raises(IntegrityError), transaction.atomic():
        RegisterSession.objects.create(register=till, cashier=make_user(), opening_float=0)


@pytest.mark.django_db
def test_database_rejects_negative_float_and_status_mismatch(cashier, till):
    with pytest.raises(IntegrityError), transaction.atomic():
        RegisterSession.objects.create(register=till, cashier=cashier, opening_float=-1)
    with pytest.raises(IntegrityError), transaction.atomic():
        RegisterSession.objects.create(
            register=till, cashier=cashier, opening_float=0, status=SessionStatus.CLOSED
        )


@pytest.mark.django_db
def test_add_register_command_adds_a_till_once():
    from django.core.management import CommandError, call_command

    call_command("add_register", code="till2", name="Till 2")
    assert Register.objects.get(code="TILL2").branch == Branch.objects.get()
    with pytest.raises(CommandError):
        call_command("add_register", code="TILL2", name="Again")


def test_session_cashiers_lists_who_the_caller_may_see(
    cashier_client, owner_client, cashier, till, till2, make_user
):
    other = make_user("zed")
    mine = cashier_client.post(OPEN, {"register": till.pk, "opening_float": "0"}, format="json")
    assert mine.status_code == 201
    theirs = login_client(other).post(
        OPEN, {"register": till2.pk, "opening_float": "0"}, format="json"
    )
    assert theirs.status_code == 201

    url = "/api/register-sessions/cashiers"
    assert cashier_client.get(url).json() == [{"id": cashier.pk, "username": cashier.username}]
    everyone = [u["username"] for u in owner_client.get(url).json()]
    assert everyone == sorted([cashier.username, other.username])
