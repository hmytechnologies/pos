from decimal import Decimal

import pytest
from django.db import DatabaseError, connection, transaction
from rest_framework.test import APIClient

from apps.catalog.models import PriceHistory, Product
from apps.inventory.models import GoodsReceipt, StockBalance, StockMovement
from apps.inventory.services import reconcile
from apps.store.models import Setting


def balance(product: Product) -> Decimal:
    return StockBalance.objects.get(product=product).qty


@pytest.mark.django_db
def test_opening_stock_sets_balance_with_one_movement(owner_client: APIClient, make_product):
    p = make_product()
    resp = owner_client.post("/api/inventory/opening-stock", {"product": p.pk, "qty": "50"})
    assert resp.status_code == 201, resp.content
    assert balance(p) == 50
    m = StockMovement.objects.get()
    assert (m.type, m.qty_before, m.qty_after, m.qty_delta) == (
        "opening", Decimal(0), Decimal(50), Decimal(50)
    )  # fmt: skip


@pytest.mark.django_db
def test_opening_stock_only_once_per_product(owner_client: APIClient, make_product):
    p = make_product()
    body = {"product": p.pk, "qty": "5"}
    assert owner_client.post("/api/inventory/opening-stock", body).status_code == 201
    assert owner_client.post("/api/inventory/opening-stock", body).status_code == 400
    assert balance(p) == 5


@pytest.mark.django_db
def test_cashier_cannot_touch_stock(cashier_client: APIClient, make_product):
    p = make_product()
    assert (
        cashier_client.post(
            "/api/inventory/opening-stock", {"product": p.pk, "qty": "1"}
        ).status_code
        == 403
    )
    assert cashier_client.get("/api/inventory/stock").status_code == 403
    assert cashier_client.get("/api/inventory/movements").status_code == 403
    assert cashier_client.get("/api/inventory/receipts").status_code == 403


def receipt_body(*lines: tuple[Product, str, str]) -> dict[str, object]:
    return {
        "supplier_name": "Zanzibar Wholesale",
        "reference": "INV-77",
        "lines": [{"product": p.pk, "qty": q, "unit_cost": c} for p, q, c in lines],
    }


@pytest.mark.django_db
def test_draft_receipt_changes_no_stock(keeper_client: APIClient, make_product):
    p = make_product()
    resp = keeper_client.post(
        "/api/inventory/receipts", receipt_body((p, "10", "650")), format="json"
    )
    assert resp.status_code == 201 and resp.json()["status"] == "draft"
    assert not StockBalance.objects.exists() and not StockMovement.objects.exists()
    p.refresh_from_db()
    assert p.last_cost == 700


@pytest.mark.django_db
def test_confirm_receipt_raises_balances_writes_movements_and_updates_cost(
    keeper_client: APIClient, make_product
):
    a, b = make_product(), make_product()
    keeper_client.post("/api/inventory/opening-stock", {"product": a.pk, "qty": "4"})
    rid = keeper_client.post(
        "/api/inventory/receipts",
        receipt_body((b, "3", "500"), (a, "10", "650.50")),
        format="json",
    ).json()["id"]
    resp = keeper_client.post(f"/api/inventory/receipts/{rid}/confirm")
    assert resp.status_code == 200 and resp.json()["status"] == "confirmed"
    assert balance(a) == 14 and balance(b) == 3
    moves = StockMovement.objects.filter(type="receipt").order_by("product_id")
    assert [
        (m.product_id, m.qty_before, m.qty_after, m.reference_type, m.reference_id) for m in moves
    ] == [
        (a.pk, Decimal(4), Decimal(14), "GoodsReceipt", str(rid)),
        (b.pk, Decimal(0), Decimal(3), "GoodsReceipt", str(rid)),
    ]
    a.refresh_from_db()
    b.refresh_from_db()
    assert (a.last_cost, b.last_cost) == (Decimal("650.50"), Decimal("500"))
    hist = PriceHistory.objects.filter(product=a, field="last_cost").get()
    assert (hist.old_value, hist.new_value) == (Decimal(700), Decimal("650.50"))


@pytest.mark.django_db
def test_confirm_twice_is_conflict_and_does_not_double_count(
    keeper_client: APIClient, make_product
):
    p = make_product()
    rid = keeper_client.post(
        "/api/inventory/receipts", receipt_body((p, "10", "1")), format="json"
    ).json()["id"]
    assert keeper_client.post(f"/api/inventory/receipts/{rid}/confirm").status_code == 200
    assert keeper_client.post(f"/api/inventory/receipts/{rid}/confirm").status_code == 409
    assert balance(p) == 10
    assert GoodsReceipt.objects.get().status == "confirmed"


@pytest.mark.django_db
def test_confirm_unknown_receipt_404(keeper_client: APIClient):
    assert keeper_client.post("/api/inventory/receipts/999/confirm").status_code == 404


@pytest.mark.django_db
@pytest.mark.parametrize("qty", ["0", "-1"])
def test_receipt_line_qty_must_be_positive(keeper_client: APIClient, make_product, qty: str):
    p = make_product()
    resp = keeper_client.post("/api/inventory/receipts", receipt_body((p, qty, "5")), format="json")
    assert resp.status_code == 400 and not GoodsReceipt.objects.exists()


@pytest.mark.django_db
def test_receipt_needs_at_least_one_line_and_non_negative_cost(
    keeper_client: APIClient, make_product
):
    p = make_product()
    assert (
        keeper_client.post("/api/inventory/receipts", receipt_body(), format="json").status_code
        == 400
    )
    assert (
        keeper_client.post(
            "/api/inventory/receipts", receipt_body((p, "1", "-5")), format="json"
        ).status_code
        == 400
    )


@pytest.mark.django_db
def test_fractional_quantities_follow_the_unit(keeper_client: APIClient, make_product):
    piece, kg = make_product("piece"), make_product("kg")
    bad = keeper_client.post(
        "/api/inventory/receipts", receipt_body((piece, "1.5", "5")), format="json"
    )
    assert bad.status_code == 400 and "qty" in str(bad.json())
    mixed = keeper_client.post(
        "/api/inventory/receipts",
        receipt_body((kg, "1.5", "5"), (piece, "1.5", "5")),
        format="json",
    )
    assert mixed.status_code == 400 and mixed.json()["lines"][0] == {}  # error sits on line 2
    assert "qty" in mixed.json()["lines"][1]
    bad_open = keeper_client.post(
        "/api/inventory/opening-stock", {"product": piece.pk, "qty": "1.5"}
    )
    assert bad_open.status_code == 400
    ok = keeper_client.post("/api/inventory/opening-stock", {"product": kg.pk, "qty": "1.255"})
    assert ok.status_code == 201 and balance(kg) == Decimal("1.255")
    too_fine = keeper_client.post(
        "/api/inventory/receipts", receipt_body((kg, "1.2555", "5")), format="json"
    )
    assert too_fine.status_code == 400


@pytest.mark.django_db
def test_movement_rows_cannot_be_updated_or_deleted(owner_client: APIClient, make_product):
    p = make_product()
    owner_client.post("/api/inventory/opening-stock", {"product": p.pk, "qty": "5"})
    for sql in (
        "UPDATE inventory_stockmovement SET qty_delta = 9",
        "DELETE FROM inventory_stockmovement",
    ):
        with pytest.raises(DatabaseError, match="immutable"), transaction.atomic():
            with connection.cursor() as cur:
                cur.execute(sql)
    assert StockMovement.objects.get().qty_delta == 5


@pytest.mark.django_db
def test_movement_arithmetic_check_constraint(owner, make_product):
    from django.db import IntegrityError

    from apps.store.services import default_branch

    p = make_product()
    with pytest.raises(IntegrityError), transaction.atomic():
        StockMovement.objects.create(
            product=p, branch=default_branch(), type="opening",
            qty_delta=5, qty_before=0, qty_after=6, user=owner,
        )  # fmt: skip


@pytest.mark.django_db
def test_reconcile_detects_a_drifted_balance(owner_client: APIClient, make_product):
    p = make_product()
    owner_client.post("/api/inventory/opening-stock", {"product": p.pk, "qty": "5"})
    assert reconcile() == []
    StockBalance.objects.filter(product=p).update(qty=7)
    assert [(r[0], r[2], r[3]) for r in reconcile()] == [(p.pk, Decimal(7), Decimal(5))]
    StockBalance.objects.filter(product=p).update(qty=5)  # leave the ledger sound for the fixture


@pytest.mark.django_db
def test_negative_stock_blocked_unless_allowed(owner, make_product):
    from apps.inventory.models import MovementType
    from apps.inventory.services import InsufficientStockError, apply_movement
    from apps.store.services import default_branch

    p = make_product()
    branch = default_branch()
    with transaction.atomic():
        apply_movement(
            product=p, branch=branch, type=MovementType.OPENING, delta=Decimal(2), user=owner
        )
    with pytest.raises(InsufficientStockError), transaction.atomic():
        apply_movement(
            product=p, branch=branch, type=MovementType.SALE, delta=Decimal(-3), user=owner
        )
    assert balance(p) == 2
    Setting.objects.filter(pk=1).update(allow_negative_stock=True)
    with transaction.atomic():
        apply_movement(
            product=p, branch=branch, type=MovementType.SALE, delta=Decimal(-3), user=owner
        )
    assert balance(p) == -1


@pytest.mark.django_db
def test_stock_on_hand_hides_cost_without_view_cost_profit(
    owner_client: APIClient, keeper_client: APIClient, make_product
):
    p = make_product(last_cost=Decimal("700"))
    make_product(name="Empty")
    owner_client.post("/api/inventory/opening-stock", {"product": p.pk, "qty": "3"})
    own = owner_client.get("/api/inventory/stock").json()["results"]
    row = next(r for r in own if r["product"] == p.pk)
    assert (row["qty"], row["last_cost"], row["stock_value"]) == ("3.000", "700.00", "2100.00")
    assert len(own) == 2 and any(r["qty"] == "0.000" for r in own)
    keeper_rows = keeper_client.get("/api/inventory/stock").json()["results"]
    assert all("last_cost" not in r and "stock_value" not in r for r in keeper_rows)
    assert "700" not in str(keeper_rows)


@pytest.mark.django_db
def test_movements_filter_by_product_type_and_date(owner_client: APIClient, make_product):
    a, b = make_product(), make_product()
    owner_client.post("/api/inventory/opening-stock", {"product": a.pk, "qty": "1"})
    owner_client.post("/api/inventory/opening-stock", {"product": b.pk, "qty": "2"})
    rid = owner_client.post(
        "/api/inventory/receipts", receipt_body((a, "5", "1")), format="json"
    ).json()["id"]
    owner_client.post(f"/api/inventory/receipts/{rid}/confirm")

    def ids(**params: object) -> int:
        query = {k: str(v) for k, v in params.items()}
        count: int = owner_client.get("/api/inventory/movements", query).json()["count"]
        return count

    assert ids() == 3
    assert ids(product=a.pk) == 2
    assert ids(type="receipt") == 1
    assert ids(product=b.pk, type="receipt") == 0
    from apps.core.dates import today_eat

    today = today_eat().isoformat()
    assert ids(date_from=today, date_to=today) == 3
    assert ids(date_from="2999-01-01") == 0
    assert ids(date_to="2000-01-01") == 0
    owner_id = owner_client.get("/api/auth/me").json()["id"]
    assert ids(user=owner_id) == 3
    assert ids(user=owner_id + 1) == 0
    bad = owner_client.get(
        "/api/inventory/movements", {"date_from": today, "date_to": "2000-01-01"}
    )
    assert bad.status_code == 400


@pytest.mark.django_db
def test_receipt_list_and_detail(keeper_client: APIClient, make_product):
    p = make_product()
    rid = keeper_client.post(
        "/api/inventory/receipts", receipt_body((p, "2", "9")), format="json"
    ).json()["id"]
    detail = keeper_client.get(f"/api/inventory/receipts/{rid}").json()
    assert detail["supplier_name"] == "Zanzibar Wholesale"
    assert detail["lines"][0]["qty"] == "2.000" and detail["lines"][0]["sku"] == p.sku
    assert keeper_client.get("/api/inventory/receipts").json()["count"] == 1


@pytest.mark.django_db
def test_failed_confirm_rolls_everything_back(keeper_client: APIClient, make_product, monkeypatch):
    from apps.catalog import services as catalog_services

    a, b = make_product(), make_product()
    rid = keeper_client.post(
        "/api/inventory/receipts", receipt_body((a, "5", "650"), (b, "7", "500")), format="json"
    ).json()["id"]
    real = catalog_services.set_last_cost
    calls: list[int] = []

    def fail_on_second(actor, product_id, cost):
        calls.append(product_id)
        if len(calls) == 2:
            raise RuntimeError("boom")
        return real(actor, product_id, cost)

    monkeypatch.setattr(catalog_services, "set_last_cost", fail_on_second)
    with pytest.raises(RuntimeError):
        keeper_client.post(f"/api/inventory/receipts/{rid}/confirm")
    assert len(calls) == 2
    assert not StockMovement.objects.exists()
    assert not StockBalance.objects.exclude(qty=0).exists()
    assert not PriceHistory.objects.exists()
    a.refresh_from_db()
    assert a.last_cost == 700
    assert GoodsReceipt.objects.get().status == "draft"


@pytest.mark.django_db
def test_apply_movement_enforces_quantity_rules(owner, make_product):
    from rest_framework.exceptions import ValidationError

    from apps.inventory.models import MovementType
    from apps.inventory.services import apply_movement
    from apps.store.services import default_branch

    piece, kg = make_product("piece"), make_product("kg")
    branch = default_branch()
    for product, delta in ((piece, Decimal("1.5")), (kg, Decimal("0.0005"))):
        with pytest.raises(ValidationError), transaction.atomic():
            apply_movement(
                product=product, branch=branch, type=MovementType.OPENING, delta=delta, user=owner
            )
    assert not StockMovement.objects.exists()


@pytest.mark.django_db
def test_unit_change_cannot_strand_fractional_stock(owner_client: APIClient, make_product):
    from apps.catalog.models import Unit

    piece_unit = Unit.objects.get(code="piece").pk
    litre_unit = Unit.objects.get(code="litre").pk

    kg = make_product("kg")
    owner_client.post("/api/inventory/opening-stock", {"product": kg.pk, "qty": "1.255"})
    bad = owner_client.patch(f"/api/products/{kg.pk}", {"unit": piece_unit}, format="json")
    assert bad.status_code == 400 and "unit" in bad.json()
    ok = owner_client.patch(f"/api/products/{kg.pk}", {"unit": litre_unit}, format="json")
    assert ok.status_code == 200  # fraction to fraction is fine

    whole = make_product("kg")
    owner_client.post("/api/inventory/opening-stock", {"product": whole.pk, "qty": "3"})
    r = owner_client.patch(f"/api/products/{whole.pk}", {"unit": piece_unit}, format="json")
    assert r.status_code == 200

    drafted = make_product("kg")
    owner_client.post("/api/inventory/receipts", receipt_body((drafted, "2.5", "1")), format="json")
    r = owner_client.patch(f"/api/products/{drafted.pk}", {"unit": piece_unit}, format="json")
    assert r.status_code == 400
