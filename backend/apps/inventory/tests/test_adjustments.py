"""Stock adjustments with a reason and manager approval, and the low-stock list (M12)."""

from decimal import Decimal
from typing import Any

import pytest
from django.contrib.auth.hashers import make_password
from django.db import DatabaseError, connection, transaction
from rest_framework.test import APIClient

from apps.accounts.models import Approval, User
from apps.accounts.tests.conftest import login_client
from apps.catalog.models import Product
from apps.inventory.models import StockAdjustment, StockBalance, StockMovement
from apps.inventory.services import apply_movement
from apps.store.models import AuditLog, Setting
from apps.store.services import default_branch

pytestmark = pytest.mark.django_db

PIN = "2468"
URL = "/api/inventory/adjustments"


@pytest.fixture
def manager(make_user) -> User:
    m: User = make_user("manager")
    m.pin_hash = make_password(PIN)
    m.save(update_fields=["pin_hash"])
    return m


@pytest.fixture
def keeper(make_user) -> User:
    k: User = make_user("stock_keeper")
    return k


@pytest.fixture
def stocked(owner: User, make_product) -> Any:
    def make(qty: str = "10", **kwargs: Any) -> Product:
        p: Product = make_product(**kwargs)
        c = login_client(owner)
        assert c.post("/api/inventory/opening-stock", {"product": p.pk, "qty": qty}).status_code
        return p

    return make


def balance(p: Product) -> Decimal:
    return StockBalance.objects.get(product=p).qty


def spec(
    p: Product,
    *,
    counted: str | None = None,
    expected: str | None = None,
    delta: str | None = None,
    **kw: Any,
) -> dict[str, Any]:
    """A count needs the qty the stock showed when counting (`expected`)."""
    body: dict[str, Any] = {"product": p.pk, "reason": kw.get("reason", "count_correction")}
    if counted is not None:
        assert expected is not None
        body["counted_qty"], body["expected_qty"] = counted, expected
    if delta is not None:
        body["delta"] = delta
    if "note" in kw:
        body["note"] = kw["note"]
    return body


def approve(c: APIClient, manager: User, adjustment: dict[str, Any]) -> str:
    resp = c.post(
        "/api/approvals",
        {"approver": manager.pk, "pin": PIN, "action": "stock_adjust", "adjustment": adjustment},
        format="json",
    )
    assert resp.status_code == 201, resp.content
    return str(resp.json()["token"])


def adjust(c: APIClient, body: dict[str, Any], approval: str = "") -> Any:
    data = dict(body)
    if approval:
        data["approval"] = approval
    return c.post(URL, data, format="json")


# --- approval -------------------------------------------------------------------------


def test_keeper_needs_a_managers_approval(keeper: User, stocked):
    p = stocked("10")
    resp = adjust(login_client(keeper), spec(p, counted="7", expected="10"))
    assert resp.status_code == 403
    body = resp.json()
    assert body["code"] == "approval_required"
    assert body["approvals"][0]["action"] == "stock_adjust"
    assert body["approvals"][0]["product"] == p.pk
    assert balance(p) == 10 and not StockAdjustment.objects.exists()


def test_approved_count_correction_writes_movement_adjustment_and_audit(
    keeper: User, manager: User, stocked
):
    p = stocked("10")
    c = login_client(keeper)
    body = spec(p, counted="7", expected="10", note="shelf count")
    resp = adjust(c, body, approve(c, manager, body))
    assert resp.status_code == 201, resp.content
    out = resp.json()
    assert (out["qty_before"], out["qty_after"], out["qty_delta"]) == ("10.000", "7.000", "-3.000")
    assert (out["counted_qty"], out["expected_qty"]) == ("7.000", "10.000")
    assert out["reason"] == "count_correction" and out["note"] == "shelf count"
    assert (out["username"], out["approver_username"]) == (keeper.username, manager.username)

    assert balance(p) == 7
    m = StockMovement.objects.filter(type="adjustment").get()
    assert (m.qty_before, m.qty_after, m.qty_delta) == (Decimal(10), Decimal(7), Decimal(-3))
    assert (m.reference_type, m.reference_id, m.user_id) == (
        "StockAdjustment", str(out["id"]), keeper.pk
    )  # fmt: skip
    adj = StockAdjustment.objects.get()
    assert adj.approver_id == manager.pk and adj.approval is not None
    assert adj.approval.used_for_type == "stock_adjustment"
    log = AuditLog.objects.get(action="stock.adjust")
    assert (log.actor_id, log.approver_id) == (keeper.pk, manager.pk)
    assert log.before == {"product": p.pk, "sku": p.sku, "qty": "10.000"}
    assert log.after == {
        "qty": "7.000",
        "counted_qty": "7.000",
        "expected_qty": "10.000",
        "reason": "count_correction",
        "note": "shelf count",
    }


def sell(p: Product, user: User, qty: str) -> None:
    """A sale's stock movement, as checkout writes it."""
    with transaction.atomic():
        apply_movement(
            product=p, branch=default_branch(), type="sale", delta=-Decimal(qty), user=user
        )


def test_count_keeps_sales_made_since_the_count(keeper: User, manager: User, stocked):
    p = stocked("45")
    c = login_client(keeper)
    body = spec(p, counted="40", expected="45")  # 5 missing from the shelf
    token = approve(c, manager, body)
    sell(p, manager, "2")  # the till sells 2 while the manager approves
    resp = adjust(c, body, token)
    assert resp.status_code == 201, resp.content
    out = resp.json()
    assert (out["qty_before"], out["qty_after"], out["qty_delta"]) == ("43.000", "38.000", "-5.000")
    assert balance(p) == 38


def test_count_that_would_now_go_below_zero_is_refused(manager: User, stocked):
    p = stocked("5")
    sell(p, manager, "3")
    resp = adjust(login_client(manager), spec(p, counted="0", expected="5"))
    assert resp.status_code == 400 and "counted_qty" in resp.json()
    assert balance(p) == 2 and not StockAdjustment.objects.exists()


def test_an_approval_is_used_once(keeper: User, manager: User, stocked):
    p = stocked("10")
    c = login_client(keeper)
    body = spec(p, delta="-1", reason="damage")
    token = approve(c, manager, body)
    assert adjust(c, body, token).status_code == 201
    again = adjust(c, body, token)
    assert again.status_code == 403 and again.json()["code"] == "approval_invalid"
    assert balance(p) == 9


@pytest.mark.parametrize(
    "change",
    [
        {"delta": "-2"},  # a different qty
        {"reason": "theft"},  # a different reason
        {"note": "something else"},  # a different note
        {"delta": None, "counted_qty": "9", "expected_qty": "10"},  # a count, not a delta
    ],
)
def test_an_approval_covers_only_what_was_approved(
    keeper: User, manager: User, stocked, change: dict[str, Any]
):
    p = stocked("10")
    c = login_client(keeper)
    body = spec(p, delta="-1", reason="damage", note="dropped")
    token = approve(c, manager, body)
    sent = {k: v for k, v in {**body, **change}.items() if v is not None}
    resp = adjust(c, sent, token)
    assert resp.status_code == 403 and resp.json()["code"] == "approval_invalid"
    assert balance(p) == 10
    assert Approval.objects.get().used_at is None


def test_an_approval_for_another_product_is_refused(keeper: User, manager: User, stocked):
    a, b = stocked("10"), stocked("10")
    c = login_client(keeper)
    token = approve(c, manager, spec(a, delta="-1"))
    assert adjust(c, spec(b, delta="-1"), token).status_code == 403
    assert balance(b) == 10


def test_a_stock_keeper_cannot_approve(make_user, keeper: User, stocked):
    other = make_user("stock_keeper")
    other.pin_hash = make_password(PIN)
    other.save(update_fields=["pin_hash"])
    p = stocked("10")
    resp = login_client(keeper).post(
        "/api/approvals",
        {
            "approver": other.pk,
            "pin": PIN,
            "action": "stock_adjust",
            "adjustment": spec(p, delta="-1"),
        },
        format="json",
    )
    assert resp.status_code == 403


def test_approval_request_needs_the_adjustment_and_nothing_else(keeper: User, manager: User):
    c = login_client(keeper)
    base = {"approver": manager.pk, "pin": PIN, "action": "stock_adjust"}
    resp = c.post("/api/approvals", base, format="json")
    assert resp.status_code == 400 and "adjustment" in resp.json()
    resp = c.post(
        "/api/approvals",
        {**base, "adjustment": {"product": 1, "delta": "-1", "reason": "damage"}, "qty": "1"},
        format="json",
    )
    assert resp.status_code == 400 and "qty" in resp.json()
    resp = c.post(
        "/api/approvals",
        {**base, "adjustment": {"product": 1, "reason": "damage"}},
        format="json",
    )
    assert resp.status_code == 400
    void = {**base, "action": "void_sale", "void": {"sale": 1, "reason": "x"}}
    void["adjustment"] = {"product": 1, "delta": "-1", "reason": "damage"}
    assert c.post("/api/approvals", void, format="json").status_code == 400


def test_manager_adjusts_on_their_own_authority(manager: User, stocked):
    p = stocked("10")
    resp = adjust(login_client(manager), spec(p, delta="-2", reason="expiry"))
    assert resp.status_code == 201, resp.content
    assert resp.json()["approver_username"] == manager.username
    assert balance(p) == 8
    adj = StockAdjustment.objects.get()
    assert adj.approver_id == manager.pk and adj.approval is None
    assert AuditLog.objects.get(action="stock.adjust").approver_id is None


def test_cashier_cannot_adjust_or_see_low_stock(make_user, stocked):
    p = stocked("10")
    c = login_client(make_user("cashier"))
    assert adjust(c, spec(p, delta="-1")).status_code == 403
    assert c.get(URL).status_code == 403
    assert c.get("/api/inventory/low-stock").status_code == 403


# --- validation -----------------------------------------------------------------------


@pytest.mark.parametrize("reason", [None, "", "lost"])
def test_adjustment_without_a_valid_reason_is_refused(manager: User, stocked, reason):
    p = stocked("10")
    body: dict[str, Any] = {"product": p.pk, "delta": "-1"}
    if reason is not None:
        body["reason"] = reason
    resp = adjust(login_client(manager), body)
    assert resp.status_code == 400 and "reason" in resp.json()
    assert balance(p) == 10


@pytest.mark.parametrize(
    "qty",
    [
        {},
        {"counted_qty": "5", "expected_qty": "10", "delta": "-1"},
        {"delta": "0"},
        {"counted_qty": "-1", "expected_qty": "10"},
        {"counted_qty": "5"},  # a count without what the stock showed
        {"delta": "-1", "expected_qty": "10"},
    ],
)
def test_adjustment_needs_exactly_one_nonzero_change(manager: User, stocked, qty):
    p = stocked("10")
    resp = adjust(login_client(manager), {"product": p.pk, "reason": "damage", **qty})
    assert resp.status_code == 400
    assert balance(p) == 10


def test_count_matching_what_the_stock_showed_is_refused(manager: User, stocked):
    p = stocked("10")
    resp = adjust(login_client(manager), spec(p, counted="10", expected="10"))
    assert resp.status_code == 400
    assert not StockAdjustment.objects.exists()


@pytest.mark.parametrize("negative_allowed", [False, True])
def test_adjustment_below_zero_is_refused_even_with_the_override(
    manager: User, stocked, negative_allowed: bool
):
    Setting.objects.filter(pk=1).update(allow_negative_stock=negative_allowed)
    p = stocked("3")
    resp = adjust(login_client(manager), spec(p, delta="-4", reason="theft"))
    assert resp.status_code == 400 and "delta" in resp.json()
    assert balance(p) == 3 and not StockAdjustment.objects.exists()


def test_adjustment_to_exactly_zero_is_allowed(manager: User, stocked):
    p = stocked("3")
    assert adjust(login_client(manager), spec(p, delta="-3", reason="theft")).status_code == 201
    assert balance(p) == 0


def test_adjustment_raising_negative_stock_is_allowed(manager: User, stocked):
    p = stocked("1")
    Setting.objects.filter(pk=1).update(allow_negative_stock=True)
    sell(p, manager, "6")  # under the override
    Setting.objects.filter(pk=1).update(allow_negative_stock=False)
    c = login_client(manager)
    assert adjust(c, spec(p, delta="2")).status_code == 201
    assert balance(p) == -3
    assert adjust(c, spec(p, counted="4", expected="-3")).status_code == 201
    assert balance(p) == 4


def test_fractions_only_for_fractional_units(manager: User, stocked):
    piece, kg = stocked("10"), stocked("10", unit="kg")
    c = login_client(manager)
    assert adjust(c, spec(piece, delta="-1.5")).status_code == 400
    assert adjust(c, spec(piece, counted="2.5", expected="10")).status_code == 400
    assert adjust(c, spec(kg, delta="-1.255")).status_code == 201
    assert balance(kg) == Decimal("8.745")


def test_product_without_stock_can_be_counted(manager: User, make_product):
    p = make_product()
    assert adjust(login_client(manager), spec(p, counted="4", expected="0")).status_code == 201
    assert balance(p) == 4


# --- records --------------------------------------------------------------------------


def test_adjustments_cannot_be_updated_or_deleted(manager: User, stocked):
    p = stocked("10")
    assert adjust(login_client(manager), spec(p, delta="-1")).status_code == 201
    pk = StockAdjustment.objects.get().pk
    for sql in (
        "UPDATE inventory_stockadjustment SET qty_after = 0 WHERE id = %s",
        "DELETE FROM inventory_stockadjustment WHERE id = %s",
    ):
        with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cur:
            cur.execute(sql, [pk])
    assert StockAdjustment.objects.get().qty_after == 9


def test_adjustment_list_filters(manager: User, keeper: User, stocked):
    a, b = stocked("10"), stocked("10")
    c = login_client(manager)
    adjust(c, spec(a, delta="-1", reason="damage"))
    adjust(c, spec(b, delta="-1", reason="theft"))
    adjust(c, spec(a, counted="5", expected="9"))
    k = login_client(keeper)
    assert k.get(URL).json()["count"] == 3
    rows = k.get(URL, {"product": a.pk}).json()["results"]
    assert [r["reason"] for r in rows] == ["count_correction", "damage"]
    assert [r["product"] for r in k.get(URL, {"reason": "theft"}).json()["results"]] == [b.pk]
    moves = k.get("/api/inventory/movements", {"type": "adjustment"}).json()
    assert moves["count"] == 3


# --- low stock ------------------------------------------------------------------------


def test_low_stock_lists_active_products_at_or_below_minimum(keeper: User, stocked, make_product):
    below = stocked("2", min_stock=Decimal(5), name="Below")
    at = stocked("5", min_stock=Decimal(5), name="At")
    stocked("6", min_stock=Decimal(5), name="Above")
    stocked("1", min_stock=Decimal(0), name="Some left")
    empty = make_product(min_stock=Decimal(0), name="Never stocked")
    stocked("0.5", min_stock=Decimal(1), unit="kg", name="Half kilo")
    stocked("1", min_stock=Decimal(5), is_active=False, name="Inactive")
    resp = login_client(keeper).get("/api/inventory/low-stock")
    assert resp.status_code == 200
    rows = resp.json()["results"]
    # Furthest below their minimum first.
    assert [r["name"] for r in rows] == ["Below", "Half kilo", "At", "Never stocked"]
    assert {r["product"] for r in rows} >= {below.pk, at.pk, empty.pk}
    assert rows[-1]["qty"] == "0.000" and rows[-1]["min_stock"] == "0.000"
    assert "last_cost" not in rows[0]  # keepers do not see cost value (D14)


def test_low_stock_shows_cost_with_view_cost_profit(owner_client: APIClient, stocked):
    stocked("1", min_stock=Decimal(3))
    row = owner_client.get("/api/inventory/low-stock").json()["results"][0]
    assert row["last_cost"] == "700.00" and row["stock_value"] == "700.00"
