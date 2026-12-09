"""Sales history (M10): filters, and cashiers seeing only their own sales."""

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.tests.conftest import login_client
from apps.core.dates import EAT

from .conftest import body, pay, seller

pytestmark = pytest.mark.django_db

SALES = "/api/sales"


def sell(c: APIClient, product: Any, qty: str = "1") -> dict[str, Any]:
    resp = pay(c, body((product, qty)))
    assert resp.status_code == 201, resp.content
    out: dict[str, Any] = resp.json()
    return out


def numbers(c: APIClient, **params: Any) -> list[str]:
    resp = c.get(SALES, params)
    assert resp.status_code == 200, resp.content
    return [row["number"] for row in resp.json()["results"]]


def at(monkeypatch: pytest.MonkeyPatch, day: int, hour: int, minute: int = 0) -> None:
    """Pretend it is now `hour`:`minute` EAT on `day` December 2026."""
    when = dt.datetime(2026, 12, day, hour, minute, tzinfo=EAT)
    monkeypatch.setattr(timezone, "now", lambda: when)


@pytest.fixture
def other_cashier(make_user) -> User:
    user: User = make_user("cashier")
    return user


def test_cashier_sees_only_their_own_sales(
    till_client, cashier, other_cashier, make_user, owner, stocked
):
    p = stocked(qty="100")
    mine = sell(till_client, p)
    theirs = sell(seller(other_cashier, "TILL2"), p)

    assert numbers(till_client) == [mine["number"]]
    assert numbers(till_client, cashier=other_cashier.pk) == []
    for path in ("", "/receipt"):
        assert till_client.get(f"{SALES}/{theirs['id']}{path}").status_code == 404
        assert till_client.get(f"{SALES}/{mine['id']}{path}").status_code == 200
    assert till_client.post(f"{SALES}/{theirs['id']}/receipt/reprint").status_code == 404

    cashiers = "/api/sales/cashiers"
    assert till_client.get(cashiers).json() == [{"id": cashier.pk, "username": cashier.username}]
    both = sorted([cashier, other_cashier], key=lambda user: user.username)
    expected = [{"id": user.pk, "username": user.username} for user in both]
    assert login_client(make_user("manager")).get(cashiers).json() == expected

    everyone = [theirs["number"], mine["number"]]  # newest first
    assert numbers(login_client(make_user("manager"))) == everyone
    assert numbers(login_client(owner)) == everyone


def test_history_row_and_page(till_client, cashier, stocked):
    p = stocked(retail_price=Decimal("1500"))
    sale = sell(till_client, p, "2")

    page = till_client.get(SALES).json()

    assert (page["count"], page["next"], page["previous"]) == (1, None, None)
    assert page["results"] == [
        {
            "id": sale["id"],
            "number": sale["number"],
            "status": "completed",
            "created_at": sale["created_at"],
            "cashier": cashier.pk,
            "cashier_username": cashier.username,
            "register_session": sale["register_session"],
            "buyer_name": "",
            "price_tier": "retail",
            "total": "3000.00",
            "fiscal_status": "not_configured",
        }
    ]


def test_history_filters(monkeypatch, till_client, cashier, other_cashier, make_user, stocked):
    cheap = stocked(retail_price=Decimal("1000"), qty="100")
    dear = stocked(retail_price=Decimal("6000"), qty="100")
    seller(other_cashier, "TILL2")
    manager = make_user("manager")
    seller(manager, "TILL3")
    # Sign in afresh after each jump in time: the 30-minute idle timeout applies.
    at(monkeypatch, 6, 23, 30)
    first = sell(login_client(cashier), cheap)  # 1,000
    at(monkeypatch, 7, 0, 30)  # 6 December in UTC, 7 December in EAT
    second = sell(login_client(other_cashier), dear)  # 6,000
    at(monkeypatch, 7, 22)
    third = sell(login_client(cashier), dear, "2")  # 12,000
    boss = login_client(manager)
    assert boss.post(f"{SALES}/{third['id']}/void", {"reason": "Wrong item"}).status_code == 200
    one, two, three = first["number"], second["number"], third["number"]

    assert numbers(boss) == [three, two, one]
    assert numbers(boss, date_from="2026-12-07") == [three, two]
    assert numbers(boss, date_to="2026-12-06") == [one]
    assert numbers(boss, date_from="2026-12-07", date_to="2026-12-07") == [three, two]
    assert numbers(boss, cashier=other_cashier.pk) == [two]
    assert numbers(boss, number=two[-6:]) == [two]
    assert numbers(boss, number=two.lower()) == [two]
    assert numbers(boss, status="voided") == [three]
    assert numbers(boss, status="completed") == [two, one]
    assert numbers(boss, min_total="6000") == [three, two]
    assert numbers(boss, max_total="6000") == [two, one]
    assert numbers(boss, min_total="2000", max_total="6000") == [two]
    assert numbers(boss, status="completed", date_from="2026-12-07") == [two]


@pytest.mark.parametrize(
    "params",
    [
        {"date_from": "2026-12-07", "date_to": "2026-12-06"},
        {"min_total": "5000", "max_total": "100"},
        {"status": "refunded"},
        {"date_from": "07/12/2026"},
        {"min_total": "abc"},
    ],
)
def test_bad_filters_are_400(till_client, params):
    assert till_client.get(SALES, params).status_code == 400


def test_sale_detail(till_client, stocked):
    sale = sell(till_client, stocked())
    resp = till_client.get(f"{SALES}/{sale['id']}")
    assert resp.status_code == 200
    assert resp.json() == sale
    assert till_client.get(f"{SALES}/999999").status_code == 404
