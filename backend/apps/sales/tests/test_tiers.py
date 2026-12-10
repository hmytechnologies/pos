"""Retail and wholesale price tiers at the till (M17, FR-016)."""

import uuid
from decimal import Decimal
from typing import Any

import pytest
from django.contrib.auth.hashers import make_password
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.catalog.models import Product
from apps.catalog.services import update_product
from apps.sales.models import HeldCart, Sale
from apps.sales.tests.conftest import CHECKOUT, seller

QUOTE = "/api/cart/quote"
HELD = "/api/held-carts"
PIN = "4321"
REASON = "Regular customer"

pytestmark = pytest.mark.django_db


@pytest.fixture
def manager(make_user) -> User:
    m: User = make_user("manager")
    m.pin_hash = make_password(PIN)
    m.save(update_fields=["pin_hash"])
    return m


@pytest.fixture
def ten_pct_client(make_user) -> APIClient:
    """A cashier with a 10% discount limit and an open session."""
    return seller(make_user("cashier", discount_limit_pct=Decimal("10")))


@pytest.fixture
def both(stocked) -> tuple[Product, Product]:
    """Soap has a wholesale price; salt does not."""
    soap = stocked(name="Soap", retail_price=Decimal("1000"), wholesale_price=Decimal("800"))
    salt = stocked(name="Salt", retail_price=Decimal("500"))
    return soap, salt


def line(product: Product, qty: str = "1", **extra: Any) -> dict[str, Any]:
    return {"product": product.pk, "qty": qty, **extra}


def amount(value: str, approval: str = "") -> dict[str, Any]:
    return {"kind": "amount", "value": value, "reason": REASON, "approval": approval}


def quote(c: APIClient, lines: list[dict[str, Any]], tier: str | None = None, **extra: Any) -> Any:
    body: dict[str, Any] = {"lines": lines, **extra}
    if tier is not None:
        body["price_tier"] = tier
    return c.post(QUOTE, body, format="json")


def checkout(
    c: APIClient, lines: list[dict[str, Any]], tier: str, *, key: str | None = None
) -> Any:
    q = quote(c, lines, tier)
    assert q.status_code == 200, q.content
    body = {
        "idempotency_key": key or str(uuid.uuid4()),
        "lines": lines,
        "price_tier": tier,
        "payments": [{"method": "cash", "tendered": "1000000"}],
        "expected_total": q.json()["total"],
    }
    return c.post(CHECKOUT, body, format="json")


def approve(c: APIClient, manager: User, product: Product, discount: dict[str, Any], **extra: Any):
    body = {
        "approver": manager.pk,
        "pin": PIN,
        "action": "discount_above_limit",
        "product": product.pk,
        "qty": "1",
        "discount": {k: v for k, v in discount.items() if k != "approval"},
        **extra,
    }
    return c.post("/api/approvals", body, format="json")


def prices(resp: Any) -> list[tuple[str, str, bool, str]]:
    return [
        (ln["name"], ln["price_tier"], ln["falls_back"], ln["unit_price"])
        for ln in resp.json()["lines"]
    ]


def test_lines_quote_at_the_chosen_tier_and_fall_back_to_retail(till_client, both):
    soap, salt = both
    cart = [line(soap, "2"), line(salt)]
    retail = quote(till_client, cart)  # retail by default
    assert retail.status_code == 200, retail.content
    assert retail.json()["price_tier"] == "retail"
    assert prices(retail) == [
        ("Soap", "retail", False, "1000.00"),
        ("Salt", "retail", False, "500.00"),
    ]
    assert retail.json()["total"] == "2500.00"

    wholesale = quote(till_client, cart, "wholesale")
    assert wholesale.status_code == 200, wholesale.content
    assert wholesale.json()["price_tier"] == "wholesale"
    assert prices(wholesale) == [
        ("Soap", "wholesale", False, "800.00"),
        ("Salt", "retail", True, "500.00"),  # no wholesale price: the screen says so
    ]
    assert [ln["list_price"] for ln in wholesale.json()["lines"]] == ["800.00", "500.00"]
    assert wholesale.json()["total"] == "2100.00"


def test_an_unknown_tier_is_refused(till_client, both):
    resp = quote(till_client, [line(both[0])], "trade")
    assert resp.status_code == 400 and "price_tier" in resp.json()


def test_the_sale_stores_its_tier_and_each_line_its_price(till_client, both, owner):
    soap, salt = both
    resp = checkout(till_client, [line(soap, "2"), line(salt)], "wholesale")
    assert resp.status_code == 201, resp.content
    sale = Sale.objects.get(pk=resp.json()["id"])
    assert (sale.price_tier, sale.total) == ("wholesale", Decimal("2100.00"))
    assert [(ln.price_tier, ln.unit_price) for ln in sale.lines.order_by("line_no")] == [
        ("wholesale", Decimal("800.00")),
        ("retail", Decimal("500.00")),
    ]
    assert resp.json()["price_tier"] == "wholesale"
    assert [ln["price_tier"] for ln in resp.json()["lines"]] == ["wholesale", "retail"]

    # Later price changes never touch the sale (FR-014).
    update_product(owner, soap, {"wholesale_price": Decimal("750")}, None)
    detail = till_client.get(f"/api/sales/{sale.pk}").json()
    assert [ln["unit_price"] for ln in detail["lines"]] == ["800.00", "500.00"]
    retail = checkout(till_client, [line(soap)], "retail")
    assert Sale.objects.get(pk=retail.json()["id"]).price_tier == "retail"


def test_a_retry_with_another_tier_is_a_different_sale(till_client, both):
    soap = both[0]
    key = str(uuid.uuid4())
    assert checkout(till_client, [line(soap)], "retail", key=key).status_code == 201
    again = checkout(till_client, [line(soap)], "retail", key=key)
    assert again.status_code == 200  # the same request: the original sale
    other = checkout(till_client, [line(soap)], "wholesale", key=key)
    assert other.status_code == 409
    assert Sale.objects.count() == 1


def test_switching_to_wholesale_rechecks_the_discount_limit(ten_pct_client, both):
    soap = both[0]
    cart = [line(soap, discount=amount("100"))]  # 10% of 1000; 12.5% of 800
    assert quote(ten_pct_client, cart, "retail").status_code == 200
    resp = quote(ten_pct_client, cart, "wholesale")
    assert resp.status_code == 403
    assert resp.json()["code"] == "approval_required"
    assert resp.json()["approvals"] == [
        {
            "action": "discount_above_limit",
            "line": 0,
            "product": soap.pk,
            "qty": "1.000",
            "sale_total": None,
            "price_tier": "wholesale",
        }
    ]


def test_switching_tiers_rechecks_the_sale_discount_too(ten_pct_client, both):
    soap, salt = both
    cart = [line(soap), line(salt)]
    sale_discount = amount("150")  # 10% of 1500; 11.5% of 1300
    assert quote(ten_pct_client, cart, "retail", sale_discount=sale_discount).status_code == 200
    resp = quote(ten_pct_client, cart, "wholesale", sale_discount=sale_discount)
    assert resp.status_code == 403
    [need] = resp.json()["approvals"]
    assert (need["line"], need["sale_total"], need["price_tier"]) == (None, "1300.00", None)


def test_an_approval_given_at_retail_does_not_cover_wholesale(ten_pct_client, both, manager):
    soap = both[0]
    discount = amount("200")  # 20% at retail, 25% at wholesale
    retail_token = approve(ten_pct_client, manager, soap, discount)
    assert retail_token.status_code == 201, retail_token.content
    token = retail_token.json()["token"]
    cart = [line(soap, discount=amount("200", token))]
    assert quote(ten_pct_client, cart, "retail").status_code == 200
    refused = quote(ten_pct_client, cart, "wholesale")
    assert refused.status_code == 403 and refused.json()["code"] == "approval_invalid"

    wholesale_token = approve(ten_pct_client, manager, soap, discount, price_tier="wholesale")
    assert wholesale_token.status_code == 201, wholesale_token.content
    cart = [line(soap, discount=amount("200", wholesale_token.json()["token"]))]
    resp = checkout(ten_pct_client, cart, "wholesale")
    assert resp.status_code == 201, resp.content
    assert resp.json()["total"] == "600.00"


def test_a_sale_discount_approval_has_no_tier(ten_pct_client, manager):
    body = {
        "approver": manager.pk,
        "pin": PIN,
        "action": "discount_above_limit",
        "sale_total": "1000",
        "price_tier": "wholesale",
        "discount": {"kind": "amount", "value": "200", "reason": REASON},
    }
    resp = ten_pct_client.post("/api/approvals", body, format="json")
    assert resp.status_code == 400 and "price_tier" in resp.json()


def test_an_override_to_the_tier_price_is_no_override(till_client, both):
    soap = both[0]
    cart = [line(soap, price_override={"unit_price": "800", "reason": REASON})]
    resp = quote(till_client, cart, "wholesale")  # cashiers may not override prices
    assert resp.status_code == 200, resp.content
    assert prices(resp) == [("Soap", "wholesale", False, "800.00")]
    assert quote(till_client, cart, "retail").status_code == 403


def test_a_held_cart_keeps_its_tier(till_client, both, owner):
    soap, salt = both
    lines = [{"product": soap.pk, "qty": "1"}, {"product": salt.pk, "qty": "1"}]
    held = till_client.post(HELD, {"lines": lines, "price_tier": "wholesale"}, format="json")
    assert held.status_code == 201, held.content
    assert (held.json()["price_tier"], held.json()["total"]) == ("wholesale", "1300.00")
    assert till_client.get(HELD).json()[0]["price_tier"] == "wholesale"

    update_product(owner, soap, {"wholesale_price": Decimal("700")}, None)
    resumed = till_client.post(f"{HELD}/{held.json()['id']}/resume")
    assert resumed.status_code == 200, resumed.content
    q = resumed.json()["quote"]
    assert q["price_tier"] == "wholesale"
    assert [(ln["unit_price"], ln["falls_back"]) for ln in q["lines"]] == [
        ("700.00", False),
        ("500.00", True),
    ]


def test_a_cart_held_before_tiers_resumes_at_retail(till_client, both, cashier):
    soap = both[0]
    old = HeldCart.objects.create(
        user=cashier,
        cart={"lines": [{"product": soap.pk, "sku": soap.sku, "name": soap.name, "qty": "1"}]},
        item_count=1,
        total=Decimal("1000"),
    )
    assert till_client.get(HELD).json()[0]["price_tier"] == "retail"
    resumed = till_client.post(f"{HELD}/{old.pk}/resume").json()
    assert resumed["quote"]["price_tier"] == "retail"
    assert resumed["quote"]["total"] == "1000.00"


def test_the_receipt_and_its_reprint_show_the_wholesale_tier(till_client, both):
    soap, _ = both
    sale_id = checkout(till_client, [line(soap)], "wholesale").json()["id"]
    receipt = till_client.get(f"/api/sales/{sale_id}/receipt")
    reprint = till_client.post(f"/api/sales/{sale_id}/receipt/reprint")
    assert receipt.json()["price_tier"] == "wholesale"
    assert reprint.json()["price_tier"] == "wholesale"
