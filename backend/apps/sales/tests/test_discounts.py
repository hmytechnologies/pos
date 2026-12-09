"""Discounts, price overrides and manager approval at the till (M9)."""

import datetime as dt
import uuid
from decimal import Decimal
from typing import Any

import pytest
from django.contrib.auth.hashers import make_password
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Approval, User
from apps.sales.models import Sale
from apps.sales.tests.conftest import CHECKOUT, seller
from apps.store.models import AuditLog

QUOTE = "/api/cart/quote"
PIN = "4321"
REASON = "Damaged box"


@pytest.fixture
def manager(make_user) -> User:
    m: User = make_user("manager")
    m.pin_hash = make_password(PIN)
    m.save(update_fields=["pin_hash"])
    return m


def line(product: Any, qty: str = "1", **extra: Any) -> dict[str, Any]:
    return {"product": product.pk, "qty": qty, **extra}


def pct(value: str, approval: str = "", reason: str = REASON) -> dict[str, Any]:
    return {"kind": "percent", "value": value, "reason": reason, "approval": approval}


def amount(value: str, approval: str = "", reason: str = REASON) -> dict[str, Any]:
    return {"kind": "amount", "value": value, "reason": reason, "approval": approval}


def quote(c: APIClient, lines: list[dict[str, Any]], sale_discount: Any = None) -> Any:
    body: dict[str, Any] = {"lines": lines}
    if sale_discount is not None:
        body["sale_discount"] = sale_discount
    return c.post(QUOTE, body, format="json")


def checkout(
    c: APIClient,
    lines: list[dict[str, Any]],
    sale_discount: Any = None,
    *,
    total: str | None = None,
    key: str | None = None,
) -> Any:
    """Pay cash for the cart at the total its quote shows (or `total`)."""
    if total is None:
        q = quote(c, lines, sale_discount)
        assert q.status_code == 200, q.content
        total = q.json()["total"]
    body: dict[str, Any] = {
        "idempotency_key": key or str(uuid.uuid4()),
        "lines": lines,
        "payments": [{"method": "cash", "tendered": "10000000"}],
        "expected_total": total,
    }
    if sale_discount is not None:
        body["sale_discount"] = sale_discount
    return c.post(CHECKOUT, body, format="json")


def approve(
    c: APIClient,
    manager: User,
    *,
    product: Any = None,
    qty: str = "1",
    sale_total: str | None = None,
    discount: dict[str, Any] | None = None,
    unit_price: str | None = None,
    reason: str = REASON,
) -> str:
    """A manager's approval for the line (`product`, `qty`), or for the sale discount
    on a sale of `sale_total`."""
    body: dict[str, Any] = {"approver": manager.pk, "pin": PIN}
    if sale_total is not None:
        body["sale_total"] = sale_total
    else:
        body["product"] = product.pk
        body["qty"] = qty
    if unit_price is not None:
        body["action"] = "price_override"
        body["price_override"] = {"unit_price": unit_price, "reason": reason}
    else:
        assert discount is not None
        body["action"] = "discount_above_limit"
        body["discount"] = {k: v for k, v in discount.items() if k != "approval"}
    resp = c.post("/api/approvals", body, format="json")
    assert resp.status_code == 201, resp.content
    return str(resp.json()["token"])


def needed(resp: Any) -> list[tuple[str, int | None]]:
    return [(a["action"], a["line"]) for a in resp.json()["approvals"]]


# The spec's approval flow


@pytest.mark.django_db
def test_cashier_discount_above_limit_needs_manager_approval(
    till_client, cashier, manager, stocked
):
    p = stocked(retail_price=Decimal("10000"), tax_category="standard")
    resp = quote(till_client, [line(p, discount=pct("10"))])
    assert resp.status_code == 403
    assert resp.json() == {
        "detail": "Manager approval needed: discount above limit",
        "code": "approval_required",
        "approvals": [
            {
                "action": "discount_above_limit",
                "line": 0,
                "product": p.pk,
                "qty": "1.000",
                "sale_total": None,
                "price_tier": "retail",
            }
        ],
    }
    assert checkout(till_client, [line(p, discount=pct("10"))], total="9000").status_code == 403
    assert not Sale.objects.exists()

    token = approve(till_client, manager, product=p, discount=pct("10"))
    cart = [line(p, discount=pct("10", token))]
    q = quote(till_client, cart).json()
    assert (q["subtotal"], q["discount_total"], q["total"]) == ("10000.00", "1000.00", "9000.00")
    assert q["vat"][0]["gross"] == "9000.00" and q["vat_total"] == "1173.91"  # 9000×15/115
    assert q["lines"][0]["line_discount"] == "1000.00" and q["lines"][0]["net_total"] == "9000.00"
    assert Approval.objects.get().used_at is None  # a quote does not use the approval

    resp = checkout(till_client, cart)
    assert resp.status_code == 201, resp.content
    sale = Sale.objects.get()
    assert (sale.subtotal, sale.discount_total, sale.total) == (
        Decimal("10000.00"),
        Decimal("1000.00"),
        Decimal("9000.00"),
    )
    assert sale.vat_total == Decimal("1173.91")
    [sold] = sale.lines.all()
    assert (sold.line_total, sold.line_discount, sold.sale_discount_share) == (
        Decimal("10000.00"),
        Decimal("1000.00"),
        Decimal("0.00"),
    )
    approval = Approval.objects.get()
    assert approval.used_at is not None and approval.used_for_id == str(sale.pk)

    row = AuditLog.objects.get(action="sale.discount")
    assert (row.actor, row.approver, row.object_id) == (cashier, manager, str(sale.pk))
    assert row.before == {"line_no": 1, "sku": p.sku, "line_total": "10000.00"}
    assert row.after == {
        "line_no": 1,
        "sku": p.sku,
        "kind": "percent",
        "value": "10.00",
        "discount": "1000.00",
        "line_total": "9000.00",
        "reason": REASON,
    }


@pytest.mark.django_db
def test_reused_approval_is_403(till_client, manager, stocked):
    p = stocked(retail_price=Decimal("10000"))
    token = approve(till_client, manager, product=p, discount=pct("10"))
    cart = [line(p, discount=pct("10", token))]
    assert checkout(till_client, cart).status_code == 201
    resp = checkout(till_client, cart, total="9000.00")
    assert resp.status_code == 403
    assert resp.json()["code"] == "approval_invalid"
    assert "already used" in resp.json()["detail"]
    assert quote(till_client, cart).status_code == 403
    assert Sale.objects.count() == 1


@pytest.mark.django_db
@pytest.mark.parametrize(
    "used",
    [
        pct("15"),  # a bigger discount
        amount("1000"),  # same TZS, different kind
        pct("10", reason="Other reason"),
    ],
)
def test_approval_for_a_different_discount_is_403(till_client, manager, stocked, used):
    p = stocked(retail_price=Decimal("10000"))
    token = approve(till_client, manager, product=p, discount=pct("10"))
    resp = quote(till_client, [line(p, discount={**used, "approval": token})])
    assert resp.status_code == 403
    assert "different discount" in resp.json()["detail"]


@pytest.mark.django_db
def test_approval_does_not_cover_a_bigger_qty(till_client, manager, stocked):
    p = stocked(retail_price=Decimal("10000"), qty="500")
    token = approve(till_client, manager, product=p, unit_price="100", reason="Clearance")
    override = {"unit_price": "100", "reason": "Clearance", "approval": token}
    resp = quote(till_client, [line(p, "500", price_override=override)])
    assert resp.status_code == 403
    assert "different price override" in resp.json()["detail"]
    token = approve(till_client, manager, product=p, discount=pct("10"))
    assert quote(till_client, [line(p, "2", discount=pct("10", token))]).status_code == 403
    assert quote(till_client, [line(p, "1", discount=pct("10", token))]).status_code == 200


@pytest.mark.django_db
def test_sale_discount_approval_covers_that_sale_total_only(till_client, manager, stocked):
    p, extra = stocked(retail_price=Decimal("2000")), stocked(retail_price=Decimal("1000000"))
    first = quote(till_client, [line(p)], sale_discount=pct("50"))
    assert first.status_code == 403
    [need] = first.json()["approvals"]
    assert (need["line"], need["product"], need["sale_total"]) == (None, None, "2000.00")

    token = approve(till_client, manager, sale_total=need["sale_total"], discount=pct("50"))
    grown = quote(till_client, [line(p), line(extra)], sale_discount=pct("50", token))
    assert grown.status_code == 403
    assert "different discount" in grown.json()["detail"]

    assert checkout(till_client, [line(p)], sale_discount=pct("50", token)).status_code == 201
    sale = Sale.objects.get()
    assert (sale.discount_total, sale.total) == (Decimal("1000.00"), Decimal("1000.00"))
    assert AuditLog.objects.get(action="sale.discount").approver == manager


@pytest.mark.django_db
def test_approval_for_another_product_or_the_sale_is_403(till_client, manager, stocked):
    p, other = stocked(), stocked()
    token = approve(till_client, manager, product=p, discount=pct("10"))
    assert quote(till_client, [line(other, discount=pct("10", token))]).status_code == 403
    assert quote(till_client, [line(p)], sale_discount=pct("10", token)).status_code == 403


@pytest.mark.django_db
def test_approval_for_a_price_override_does_not_cover_a_discount(till_client, manager, stocked):
    p = stocked(retail_price=Decimal("1000"))
    token = approve(till_client, manager, product=p, unit_price="900")
    resp = quote(till_client, [line(p, discount=pct("10", token))])
    assert resp.status_code == 403
    assert "for a price override, not a discount above limit" in resp.json()["detail"]


@pytest.mark.django_db
def test_approval_belongs_to_the_cashier_who_asked(till_client, make_user, manager, stocked):
    p = stocked()
    token = approve(till_client, manager, product=p, discount=pct("10"))
    other = seller(make_user("cashier"), "TILL2")
    assert quote(other, [line(p, discount=pct("10", token))]).status_code == 403


@pytest.mark.django_db
def test_one_approval_covers_one_line_only(till_client, manager, stocked):
    p = stocked()
    token = approve(till_client, manager, product=p, discount=pct("10"))
    resp = quote(till_client, [line(p, discount=pct("10", token))] * 2)
    assert resp.status_code == 403
    assert needed(resp) == [("discount_above_limit", 1)]


@pytest.mark.django_db
def test_expired_approval_is_403(till_client, manager, stocked):
    p = stocked()
    token = approve(till_client, manager, product=p, discount=pct("10"))
    Approval.objects.update(expires_at=timezone.now() - dt.timedelta(seconds=1))
    resp = quote(till_client, [line(p, discount=pct("10", token))])
    assert resp.status_code == 403 and "expired" in resp.json()["detail"]


@pytest.mark.django_db
def test_approval_fails_if_the_approver_lost_the_permission(till_client, manager, stocked):
    p = stocked()
    token = approve(till_client, manager, product=p, discount=pct("10"))
    manager.permission_revokes = ["approve"]
    manager.save(update_fields=["permission_revokes"])
    assert quote(till_client, [line(p, discount=pct("10", token))]).status_code == 403


@pytest.mark.django_db
def test_failed_checkout_leaves_the_approval_unused(till_client, manager, stocked):
    p = stocked()
    token = approve(till_client, manager, product=p, discount=pct("10"))
    cart = [line(p, discount=pct("10", token))]
    assert checkout(till_client, cart, total="1.00").status_code == 409  # stale total
    assert Approval.objects.get().used_at is None
    assert checkout(till_client, cart).status_code == 201


@pytest.mark.django_db
def test_retry_after_success_returns_the_sale_without_reusing_the_approval(
    till_client, manager, stocked
):
    p = stocked()
    token = approve(till_client, manager, product=p, discount=pct("10"))
    cart = [line(p, discount=pct("10", token))]
    key = str(uuid.uuid4())
    first = checkout(till_client, cart, total="900.00", key=key)
    again = checkout(till_client, cart, total="900.00", key=key)
    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json()["id"] == again.json()["id"]


# Limits


@pytest.mark.django_db
def test_discount_within_the_cashiers_limit_needs_no_approval(make_user, stocked):
    c = seller(make_user("cashier", discount_limit_pct=Decimal("5")))
    p = stocked(retail_price=Decimal("1000"))
    assert quote(c, [line(p, discount=pct("5"))]).status_code == 200
    assert quote(c, [line(p, discount=amount("50"))]).status_code == 200
    assert quote(c, [line(p, discount=pct("5.01"))]).status_code == 403
    assert quote(c, [line(p, discount=amount("51"))]).status_code == 403
    assert quote(c, [line(p)], sale_discount=pct("5")).status_code == 200
    assert quote(c, [line(p)], sale_discount=pct("6")).status_code == 403


@pytest.mark.django_db
def test_limit_uses_the_exact_percent_not_the_rounded_amount(make_user, stocked):
    c = seller(make_user("cashier", discount_limit_pct=Decimal("10")))
    p = stocked(retail_price=Decimal("1005"))
    body = quote(c, [line(p, discount=pct("10"))]).json()
    assert body["lines"][0]["line_discount"] == "101.00"  # 100.50 rounds up, still 10%


@pytest.mark.django_db
def test_sale_discount_stacked_on_a_line_discount_counts_against_the_limit(make_user, stocked):
    c = seller(make_user("cashier", discount_limit_pct=Decimal("10")))
    p, q = stocked(retail_price=Decimal("1000")), stocked(retail_price=Decimal("1000"))
    resp = quote(c, [line(p, discount=pct("10")), line(q)], sale_discount=pct("5"))
    assert resp.status_code == 403
    assert needed(resp) == [("discount_above_limit", None)]
    assert resp.json()["approvals"][0]["sale_total"] == "1900.00"  # before the sale discount


@pytest.mark.django_db
def test_manager_discounts_own_sale_without_pin_and_is_audited(manager, stocked):
    c = seller(manager)
    p = stocked(retail_price=Decimal("10000"))
    assert checkout(c, [line(p, discount=pct("50"))]).status_code == 201
    row = AuditLog.objects.get(action="sale.discount")
    assert (row.actor, row.approver) == (manager, None)
    assert row.after["discount"] == "5000.00" and row.after["reason"] == REASON
    assert not Approval.objects.exists()


@pytest.mark.django_db
def test_cart_needing_two_approvals_lists_both(till_client, stocked):
    p = stocked()
    resp = quote(till_client, [line(p, price_override={"unit_price": "800", "reason": "Match"})])
    assert resp.json()["detail"] == "Manager approval needed: price override"
    resp = quote(
        till_client,
        [line(p, price_override={"unit_price": "800", "reason": "Match"}, discount=pct("10"))],
        sale_discount=pct("1"),
    )
    assert resp.status_code == 403
    assert resp.json()["detail"] == "Manager approval needed: price override, discount above limit"
    assert needed(resp) == [
        ("price_override", 0),
        ("discount_above_limit", 0),
        ("discount_above_limit", None),
    ]


# Discount rules


@pytest.mark.django_db
def test_discount_larger_than_the_line_total_is_refused(manager, stocked):
    c = seller(manager)
    p = stocked(retail_price=Decimal("1000"))
    resp = quote(c, [line(p, discount=amount("1001"))])
    assert resp.status_code == 400
    assert resp.json() == {
        "lines": {"0": {"discount": ["A discount larger than the line total is refused."]}}
    }
    assert quote(c, [line(p, discount=amount("1000"))]).json()["total"] == "0.00"


@pytest.mark.django_db
def test_sale_discount_larger_than_the_sale_total_is_refused(manager, stocked):
    c = seller(manager)
    p = stocked(retail_price=Decimal("1000"))
    resp = quote(c, [line(p, discount=amount("200"))], sale_discount=amount("801"))
    assert resp.status_code == 400
    assert "sale_discount" in resp.json()


@pytest.mark.django_db
@pytest.mark.parametrize(
    "discount",
    [
        pct("101"),
        pct("0"),
        amount("10.50"),
        pct("10", reason=""),
        {"kind": "half", "value": "10", "reason": REASON},
    ],
)
def test_bad_discounts_are_refused(manager, stocked, discount):
    c = seller(manager)
    p = stocked()
    assert quote(c, [line(p, discount=discount)]).status_code == 400
    assert quote(c, [line(p)], sale_discount=discount).status_code == 400


@pytest.mark.django_db
def test_sale_discount_is_spread_pro_rata_and_vat_follows(manager, stocked):
    c = seller(manager)
    std = stocked(retail_price=Decimal("6000"), tax_category="standard")
    zero = stocked(retail_price=Decimal("3000"), tax_category="zero_rated")
    exempt = stocked(retail_price=Decimal("1000"), tax_category="exempt")
    cart = [line(std), line(zero), line(exempt, discount=amount("100"))]
    body = quote(c, cart, sale_discount=amount("1001")).json()
    # 1001 over 6000/3000/900 (after the line discount): 606, 303, 91 → 1000; +1 to the largest
    assert [x["sale_discount_share"] for x in body["lines"]] == ["607.00", "303.00", "91.00"]
    assert [x["net_total"] for x in body["lines"]] == ["5393.00", "2697.00", "809.00"]
    assert (body["subtotal"], body["sale_discount"], body["discount_total"], body["total"]) == (
        "10000.00",
        "1001.00",
        "1101.00",
        "8899.00",
    )
    assert body["vat"] == [
        {"tax_category": "standard", "rate": "15.0000", "gross": "5393.00", "vat": "703.43"},
        {"tax_category": "zero_rated", "rate": "0.0000", "gross": "2697.00", "vat": "0.00"},
        {"tax_category": "exempt", "rate": "0.0000", "gross": "809.00", "vat": "0.00"},
    ]

    assert checkout(c, cart, sale_discount=amount("1001")).status_code == 201
    sale = Sale.objects.get()
    assert sale.total == Decimal("8899.00") and sale.discount_total == Decimal("1101.00")
    shares = [x.sale_discount_share for x in sale.lines.all()]
    assert shares == [Decimal("607.00"), Decimal("303.00"), Decimal("91.00")]
    receipt = c.get(f"/api/sales/{sale.pk}/receipt").json()
    assert receipt["sale_discount"] == "1001.00" and receipt["discount_total"] == "1101.00"
    assert [x["line_discount"] for x in receipt["lines"]] == ["0.00", "0.00", "100.00"]
    sale_row = AuditLog.objects.get(action="sale.discount", before__total="9900.00")
    assert sale_row.before == {"total": "9900.00"}
    assert sale_row.after["total"] == "8899.00"


# Price override


@pytest.mark.django_db
def test_price_override_needs_permission_or_approval_and_a_reason(
    till_client, cashier, manager, stocked
):
    p = stocked(retail_price=Decimal("1000"))
    override = {"unit_price": "800", "reason": "Price match"}
    resp = quote(till_client, [line(p, "2", price_override=override)])
    assert resp.status_code == 403
    assert needed(resp) == [("price_override", 0)]

    no_reason = quote(till_client, [line(p, price_override={"unit_price": "800", "reason": ""})])
    assert no_reason.status_code == 400

    token = approve(
        till_client, manager, product=p, qty="2", unit_price="800", reason="Price match"
    )
    cart = [line(p, "2", price_override={**override, "approval": token})]
    body = quote(till_client, cart).json()
    assert body["lines"][0]["list_price"] == "1000.00"
    assert body["lines"][0]["unit_price"] == "800.00"
    assert body["total"] == "1600.00"
    assert checkout(till_client, cart).status_code == 201
    [sold] = Sale.objects.get().lines.all()
    assert sold.unit_price == Decimal("800.00") and sold.line_total == Decimal("1600.00")
    row = AuditLog.objects.get(action="sale.price_override")
    assert (row.actor, row.approver) == (cashier, manager)
    assert row.before == {"line_no": 1, "sku": p.sku, "unit_price": "1000.00"}
    assert row.after == {
        "line_no": 1,
        "sku": p.sku,
        "unit_price": "800.00",
        "reason": "Price match",
    }


@pytest.mark.django_db
def test_price_override_with_permission_needs_no_approval(manager, stocked):
    c = seller(manager)
    p = stocked(retail_price=Decimal("1000"))
    cart = [line(p, price_override={"unit_price": "1200", "reason": "Special order"})]
    assert checkout(c, cart).status_code == 201
    row = AuditLog.objects.get(action="sale.price_override")
    assert (row.actor, row.approver) == (manager, None)


@pytest.mark.django_db
def test_override_to_the_list_price_is_no_override(till_client, stocked):
    p = stocked(retail_price=Decimal("1000"))
    cart = [line(p, price_override={"unit_price": "1000", "reason": "none"})]
    assert checkout(till_client, cart).status_code == 201
    assert not AuditLog.objects.filter(action="sale.price_override").exists()


@pytest.mark.django_db
def test_discount_applies_to_the_overridden_price(manager, stocked):
    c = seller(manager)
    p = stocked(retail_price=Decimal("1000"))
    cart = [line(p, "3", price_override={"unit_price": "500", "reason": "x"}, discount=pct("10"))]
    body = quote(c, cart).json()
    assert body["lines"][0]["line_total"] == "1500.00"
    assert body["lines"][0]["line_discount"] == "150.00"
    assert body["total"] == "1350.00"


# Reasons


@pytest.mark.django_db
def test_discount_within_the_limit_needs_no_reason(make_user, stocked):
    c = seller(make_user("cashier", discount_limit_pct=Decimal("5")))
    p = stocked(retail_price=Decimal("1000"))
    cart = [line(p, discount={"kind": "percent", "value": "5"})]  # no reason field at all
    assert checkout(c, cart).status_code == 201
    assert checkout(c, [line(p)], sale_discount=amount("50", reason="")).status_code == 201
    rows = AuditLog.objects.filter(action="sale.discount")
    assert [r.after["reason"] for r in rows] == ["", ""]  # still audited


@pytest.mark.django_db
def test_cashier_above_limit_without_reason_is_asked_for_approval(till_client, stocked):
    p = stocked()
    resp = quote(till_client, [line(p, discount=pct("10", reason=""))])
    assert resp.status_code == 403  # the approval prompt collects the reason
    assert resp.json()["code"] == "approval_required"


@pytest.mark.django_db
def test_approval_reason_must_match_the_cart(till_client, manager, stocked):
    p = stocked()
    token = approve(till_client, manager, product=p, discount=pct("10", reason="Promo"))
    assert quote(till_client, [line(p, discount=pct("10", token, reason=""))]).status_code == 403
    assert (
        quote(till_client, [line(p, discount=pct("10", token, reason="Promo"))]).status_code == 200
    )


@pytest.mark.django_db
def test_manager_above_own_limit_must_give_a_reason(make_user, stocked):
    boss = make_user("manager", discount_limit_pct=Decimal("10"))
    c = seller(boss)
    p = stocked()
    assert quote(c, [line(p, discount=pct("10", reason=""))]).status_code == 200
    resp = quote(c, [line(p, discount=pct("50", reason=""))])
    assert resp.status_code == 400
    assert resp.json() == {
        "lines": {"0": {"discount": ["Give a reason for a discount above the usual limit."]}}
    }
    resp = quote(c, [line(p)], sale_discount=pct("50", reason=""))
    assert resp.status_code == 400 and "sale_discount" in resp.json()
    assert quote(c, [line(p, discount=pct("50", reason="Promo"))]).status_code == 200
