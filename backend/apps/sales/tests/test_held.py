"""Held carts (M15): hold, list, resume once at current prices, delete by a manager."""

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.tests.conftest import login_client
from apps.catalog.models import Product, Unit
from apps.inventory.models import StockBalance, StockMovement
from apps.sales.models import HeldCart
from apps.store.models import AuditLog
from apps.tax.models import TaxRate

from .conftest import seller
from .test_checkout_concurrency import concurrent, race, seeded, two_tills  # noqa: F401

pytestmark = pytest.mark.django_db

HELD = "/api/held-carts"


def hold(c: APIClient, *lines: tuple[Product | int, str]) -> Any:
    data = {"lines": [{"product": getattr(p, "pk", p), "qty": q} for p, q in lines]}
    return c.post(HELD, data, format="json")


def held_id(c: APIClient, *lines: tuple[Product | int, str]) -> int:
    resp = hold(c, *lines)
    assert resp.status_code == 201, resp.content
    return int(resp.json()["id"])


def resume(c: APIClient, pk: int) -> Any:
    return c.post(f"{HELD}/{pk}/resume")


def listed(c: APIClient) -> list[int]:
    resp = c.get(HELD)
    assert resp.status_code == 200
    return [row["id"] for row in resp.json()]


@pytest.fixture
def manager(make_user) -> User:
    m: User = make_user("manager")
    return m


def test_hold_stores_the_cart_and_lists_it(till_client, stocked):
    a: Product = stocked(retail_price=Decimal("1150"))
    b: Product = stocked(retail_price=Decimal("500"))
    resp = hold(till_client, (a, "2"), (b, "1"))
    assert resp.status_code == 201, resp.content
    data = resp.json()
    assert data["item_count"] == 2
    assert data["total"] == "2800.00"
    assert [(row["product"], row["sku"], row["name"], row["qty"]) for row in data["lines"]] == [
        (a.pk, a.sku, a.name, "2.000"),
        (b.pk, b.sku, b.name, "1.000"),
    ]
    rows = till_client.get(HELD).json()
    assert [r["id"] for r in rows] == [data["id"]]
    assert rows[0]["created_at"] and rows[0]["item_count"] == 2


def test_an_empty_cart_cannot_be_held(till_client):
    resp = hold(till_client)
    assert resp.status_code == 400
    assert HeldCart.objects.count() == 0


def test_a_cart_with_an_inactive_product_or_bad_qty_is_refused(till_client, stocked):
    gone: Product = stocked(is_active=False)
    whole: Product = stocked()
    resp = hold(till_client, (gone, "1"), (whole, "0.5"))
    assert resp.status_code == 400
    assert set(resp.json()["lines"]) == {"0", "1"}
    assert HeldCart.objects.count() == 0


def test_holding_resuming_and_deleting_never_change_stock(till_client, stocked, manager):
    p: Product = stocked("5")
    movements = StockMovement.objects.count()
    first = held_id(till_client, (p, "3"))
    second = held_id(till_client, (p, "4"))
    assert resume(till_client, first).status_code == 200
    assert login_client(manager).delete(f"{HELD}/{second}").status_code == 204
    assert StockMovement.objects.count() == movements
    assert StockBalance.objects.get(product=p).qty == Decimal("5")


def test_resume_requotes_at_current_prices_and_rates(till_client, stocked):
    p: Product = stocked(retail_price=Decimal("1150"))
    pk = held_id(till_client, (p, "2"))
    Product.objects.filter(pk=p.pk).update(retail_price=Decimal("1180"))
    TaxRate.objects.filter(jurisdiction="ZNZ", category="standard").update(rate=Decimal("18"))

    resp = resume(till_client, pk)

    assert resp.status_code == 200, resp.content
    data = resp.json()
    assert data["id"] == pk
    assert data["dropped"] == []
    q = data["quote"]
    assert [(line["product"], line["qty"], line["unit_price"]) for line in q["lines"]] == [
        (p.pk, "2.000", "1180.00")
    ]
    assert q["total"] == "2360.00"
    assert q["vat"] == [
        {"tax_category": "standard", "rate": "18.0000", "gross": "2360.00", "vat": "360.00"}
    ]
    held = HeldCart.objects.get(pk=pk)
    assert held.resumed_at is not None and held.resumed_by is not None


def test_resume_drops_a_deactivated_product_with_a_notice(till_client, stocked):
    kept: Product = stocked()
    gone: Product = stocked(name="Old soap")
    pk = held_id(till_client, (kept, "1"), (gone, "2"))
    Product.objects.filter(pk=gone.pk).update(is_active=False)

    data = resume(till_client, pk).json()

    assert [line["product"] for line in data["quote"]["lines"]] == [kept.pk]
    assert data["dropped"] == [
        {
            "product": gone.pk,
            "sku": gone.sku,
            "name": "Old soap",
            "qty": "2.000",
            "reason": "Old soap is no longer sold.",
        }
    ]
    assert data["quote"]["total"] == "1000.00"


def test_resume_drops_a_fraction_the_unit_no_longer_allows(till_client, stocked):
    p: Product = stocked(unit="kg", retail_price=Decimal("4500"))
    pk = held_id(till_client, (p, "0.355"))
    Product.objects.filter(pk=p.pk).update(unit=Unit.objects.get(code="piece"))

    data = resume(till_client, pk).json()

    assert data["quote"]["lines"] == [] and data["quote"]["total"] == "0.00"
    assert [d["reason"] for d in data["dropped"]] == [
        f"{p.name} is counted in whole piece; no fractions."
    ]


def test_a_cart_resumes_only_once(till_client, stocked):
    p: Product = stocked()
    pk = held_id(till_client, (p, "1"))
    assert resume(till_client, pk).status_code == 200
    again = resume(till_client, pk)
    assert again.status_code == 409
    assert "already been resumed" in again.json()["detail"]
    assert listed(till_client) == []


def test_resuming_needs_an_open_register_session(till_client, stocked, make_user):
    p: Product = stocked()
    pk = held_id(till_client, (p, "1"))
    resp = resume(login_client(make_user("manager")), pk)
    assert resp.status_code == 409
    assert "Open the register" in resp.json()["detail"]
    assert HeldCart.objects.get(pk=pk).resumed_at is None


def test_a_missing_tax_rate_leaves_the_cart_held(till_client, stocked):
    p: Product = stocked()
    pk = held_id(till_client, (p, "1"))
    TaxRate.objects.filter(jurisdiction="ZNZ", category="standard").delete()

    assert resume(till_client, pk).status_code == 409
    assert HeldCart.objects.get(pk=pk).resumed_at is None
    assert listed(till_client) == [pk]


def test_resume_held_lets_a_user_resume_anyones_cart(till_client, stocked, make_user):
    p: Product = stocked()
    pk = held_id(till_client, (p, "1"))
    other = seller(make_user("cashier"), "TILL2")  # cashiers hold resume_held by default
    assert listed(other) == [pk]
    assert resume(other, pk).status_code == 200


def test_without_resume_held_a_user_resumes_only_their_own(till_client, stocked, make_user):
    p: Product = stocked()
    theirs = held_id(till_client, (p, "1"))
    c = seller(make_user("cashier", permission_revokes=["resume_held"]), "TILL2")
    mine = held_id(c, (p, "2"))

    assert listed(c) == [mine]
    assert resume(c, theirs).status_code == 404
    assert resume(c, mine).status_code == 200
    assert HeldCart.objects.get(pk=theirs).resumed_at is None


def test_old_carts_stay_listed_and_a_manager_deletes_them(till_client, stocked, manager):
    p: Product = stocked()
    pk = held_id(till_client, (p, "1"))
    HeldCart.objects.filter(pk=pk).update(created_at=timezone.now() - dt.timedelta(days=3))
    assert listed(till_client) == [pk]

    assert till_client.delete(f"{HELD}/{pk}").status_code == 403
    resp = login_client(manager).delete(f"{HELD}/{pk}")

    assert resp.status_code == 204
    assert not HeldCart.objects.filter(pk=pk).exists()
    log = AuditLog.objects.get(action="held_cart.delete")
    assert log.object_id == str(pk)
    assert log.before is not None and log.before["cart"]["lines"][0]["product"] == p.pk
    assert login_client(manager).delete(f"{HELD}/{pk}").status_code == 404


def test_a_resumed_cart_cannot_be_deleted(till_client, stocked, manager):
    p: Product = stocked()
    pk = held_id(till_client, (p, "1"))
    resume(till_client, pk)
    assert login_client(manager).delete(f"{HELD}/{pk}").status_code == 409


@concurrent
def test_concurrent_resumes_give_one_winner(two_tills, make_product):  # noqa: F811
    a, b = two_tills
    p: Product = make_product()
    pk = held_id(login_client(a), (p, "1"))

    codes = race(
        [(a, lambda c: resume(c, pk).status_code)] * 2 + [(b, lambda c: resume(c, pk).status_code)]
    )

    assert codes == [200, 409, 409]
    assert HeldCart.objects.get(pk=pk).resumed_at is not None
