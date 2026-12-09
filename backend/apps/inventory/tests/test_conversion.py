"""M16: purchase unit and conversion factor, receiving in purchase units (FR-015)."""

from decimal import Decimal
from typing import Any

import pytest
from django.db import IntegrityError, transaction
from rest_framework.test import APIClient

from apps.catalog.models import PriceHistory, Product, Unit
from apps.inventory.models import GoodsReceiptLine, StockBalance, StockMovement


def unit(code: str) -> int:
    return Unit.objects.get(code=code).pk


def cartons(make_product, factor: str = "24", **kwargs: object) -> Product:
    product: Product = make_product(
        purchase_unit=Unit.objects.get(code="carton"),
        conversion_factor=Decimal(factor),
        **kwargs,
    )
    return product


def receive(client: APIClient, *lines: dict[str, object]) -> Any:
    body = {"supplier_name": "Mwembe Ladu Wholesale", "lines": list(lines)}
    return client.post("/api/inventory/receipts", body, format="json")


def line(p: Product, qty: str, cost: str, in_purchase_unit: bool = True) -> dict[str, object]:
    return {"product": p.pk, "qty": qty, "unit_cost": cost, "in_purchase_unit": in_purchase_unit}


def product_body(**kwargs: object) -> dict[str, object]:
    body: dict[str, object] = {
        "sku": "SODA-24",
        "name": "Soda 300ml",
        "unit": unit("piece"),
        "retail_price": "1000",
        "last_cost": "700",
    }
    body.update(kwargs)
    return body


@pytest.mark.django_db
def test_product_has_purchase_unit_and_factor(keeper_client: APIClient):
    resp = keeper_client.post(
        "/api/products",
        product_body(purchase_unit=unit("carton"), conversion_factor="24"),
        format="json",
    )
    assert resp.status_code == 201, resp.content
    data = resp.json()
    assert (data["purchase_unit_code"], data["conversion_factor"]) == ("carton", "24.000")

    cleared = keeper_client.patch(
        f"/api/products/{data['id']}",
        {"purchase_unit": None, "conversion_factor": None},
        format="json",
    )
    assert cleared.status_code == 200
    assert (cleared.json()["purchase_unit"], cleared.json()["conversion_factor"]) == (None, None)


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("fields", "error_field"),
    [
        ({"purchase_unit": "carton", "conversion_factor": "0"}, "conversion_factor"),
        ({"purchase_unit": "carton", "conversion_factor": "-24"}, "conversion_factor"),
        ({"purchase_unit": "carton", "conversion_factor": "24.5"}, "conversion_factor"),
        ({"purchase_unit": "carton"}, "conversion_factor"),
        ({"conversion_factor": "24"}, "purchase_unit"),
    ],
)
def test_invalid_conversion_is_refused(
    keeper_client: APIClient, fields: dict[str, str], error_field: str
):
    body: dict[str, object] = dict(fields)
    if "purchase_unit" in fields:
        body["purchase_unit"] = unit(fields["purchase_unit"])
    resp = keeper_client.post("/api/products", product_body(**body), format="json")
    assert resp.status_code == 400 and error_field in resp.json(), resp.content
    assert not Product.objects.exists()


@pytest.mark.django_db
def test_fractional_factor_only_for_fractional_sale_units(keeper_client: APIClient):
    rice = product_body(unit=unit("kg"), purchase_unit=unit("box"), conversion_factor="12.5")
    resp = keeper_client.post("/api/products", rice, format="json")
    assert resp.status_code == 201, resp.content
    # The sale unit cannot become whole while the factor is fractional.
    pid = resp.json()["id"]
    bad = keeper_client.patch(f"/api/products/{pid}", {"unit": unit("piece")}, format="json")
    assert bad.status_code == 400 and "conversion_factor" in bad.json()
    bad = keeper_client.patch(f"/api/products/{pid}", {"conversion_factor": "0"}, format="json")
    assert bad.status_code == 400 and "conversion_factor" in bad.json()


@pytest.mark.django_db
def test_database_refuses_incomplete_conversion(make_product):
    p = make_product()
    p.purchase_unit = Unit.objects.get(code="carton")
    with pytest.raises(IntegrityError), transaction.atomic():
        p.save()


@pytest.mark.django_db
def test_receiving_cartons_raises_pieces_and_sets_cost_per_piece(
    keeper_client: APIClient, make_product
):
    soda = cartons(make_product)
    resp = receive(keeper_client, line(soda, "3", "1000"))
    assert resp.status_code == 201, resp.content
    assert resp.json()["lines"][0] == {
        "product": soda.pk,
        "sku": soda.sku,
        "name": soda.name,
        "qty": "3.000",
        "unit_cost": "1000.00",
        "in_purchase_unit": True,
        "unit_code": "carton",
        "factor": "24.000",
        "sale_qty": "72.000",
        "sale_unit_cost": "41.67",  # 1000 / 24 = 41.666..., half-up
    }
    rid = resp.json()["id"]
    assert keeper_client.post(f"/api/inventory/receipts/{rid}/confirm").status_code == 200

    assert StockBalance.objects.get(product=soda).qty == 72
    m = StockMovement.objects.get(product=soda)
    assert (m.type, m.qty_delta, m.purchase_qty, m.purchase_unit) == (
        "receipt", Decimal(72), Decimal(3), "carton"
    )  # fmt: skip
    soda.refresh_from_db()
    assert soda.last_cost == Decimal("41.67")
    hist = PriceHistory.objects.get(product=soda, field="last_cost")
    assert (hist.old_value, hist.new_value) == (Decimal(700), Decimal("41.67"))

    listed = keeper_client.get("/api/inventory/movements", {"product": soda.pk}).json()
    assert (listed["results"][0]["purchase_qty"], listed["results"][0]["purchase_unit"]) == (
        "3.000",
        "carton",
    )


@pytest.mark.django_db
def test_cost_per_piece_rounds_half_up(keeper_client: APIClient, make_product):
    p = cartons(make_product, factor="8")
    rid = receive(keeper_client, line(p, "1", "1")).json()["id"]  # 0.125
    keeper_client.post(f"/api/inventory/receipts/{rid}/confirm")
    p.refresh_from_db()
    assert p.last_cost == Decimal("0.13")


@pytest.mark.django_db
def test_sale_unit_lines_mix_with_carton_lines(keeper_client: APIClient, make_product):
    soda = cartons(make_product)
    resp = receive(keeper_client, line(soda, "2", "960"), line(soda, "5", "45", False))
    assert resp.status_code == 201, resp.content
    plain = resp.json()["lines"][1]
    assert (plain["unit_code"], plain["factor"], plain["sale_qty"]) == ("piece", "1.000", "5.000")
    keeper_client.post(f"/api/inventory/receipts/{resp.json()['id']}/confirm")
    assert StockBalance.objects.get(product=soda).qty == 53
    moves = StockMovement.objects.filter(product=soda).order_by("id")
    assert [(m.qty_delta, m.purchase_qty, m.purchase_unit) for m in moves] == [
        (Decimal(48), Decimal(2), "carton"),
        (Decimal(5), None, ""),
    ]
    soda.refresh_from_db()
    assert soda.last_cost == 45  # the last line's per-piece cost


@pytest.mark.django_db
def test_changing_the_factor_does_not_alter_receipts(keeper_client: APIClient, make_product):
    soda = cartons(make_product)
    done = receive(keeper_client, line(soda, "3", "1200")).json()["id"]
    keeper_client.post(f"/api/inventory/receipts/{done}/confirm")
    draft = receive(keeper_client, line(soda, "1", "1200")).json()["id"]

    resp = keeper_client.patch(
        f"/api/products/{soda.pk}", {"conversion_factor": "12"}, format="json"
    )
    assert resp.status_code == 200

    old = keeper_client.get(f"/api/inventory/receipts/{done}").json()["lines"][0]
    assert (old["factor"], old["sale_qty"], old["sale_unit_cost"]) == ("24.000", "72.000", "50.00")
    # A draft keeps the factor it was entered with: what the keeper saw is what is received.
    keeper_client.post(f"/api/inventory/receipts/{draft}/confirm")
    assert StockBalance.objects.get(product=soda).qty == 96
    soda.refresh_from_db()
    assert soda.last_cost == 50
    assert StockMovement.objects.filter(product=soda).count() == 2


@pytest.mark.django_db
def test_purchase_unit_needed_to_receive_in_it(keeper_client: APIClient, make_product):
    plain = make_product()
    resp = receive(keeper_client, line(plain, "3", "1000"))
    assert resp.status_code == 400
    assert "in_purchase_unit" in resp.json()["lines"][0]
    assert not GoodsReceiptLine.objects.exists()


@pytest.mark.django_db
def test_purchase_quantities_follow_their_units(keeper_client: APIClient, make_product):
    soda = cartons(make_product)
    resp = receive(keeper_client, line(soda, "2", "1"), line(soda, "1.5", "1"))
    assert resp.status_code == 400
    errors = resp.json()["lines"]
    assert errors[0] == {} and "carton" in errors[1]["qty"][0]

    # Whole boxes of a kg product: 2.5 kg a box, 3 boxes is 7.5 kg.
    rice = make_product(
        "kg", purchase_unit=Unit.objects.get(code="box"), conversion_factor=Decimal("2.5")
    )
    resp = receive(keeper_client, line(rice, "3", "10000"))
    assert resp.status_code == 201 and resp.json()["lines"][0]["sale_qty"] == "7.500"

    # More than 3 decimals in the sale unit cannot be stored, so it is refused.
    oil = make_product(
        "kg", purchase_unit=Unit.objects.get(code="litre"), conversion_factor=Decimal("0.915")
    )
    resp = receive(keeper_client, line(oil, "1.5", "5000"))
    assert resp.status_code == 400 and "1.3725 kg" in resp.json()["lines"][0]["qty"][0]

    # A qty whose sale-unit total does not fit numeric(12,3) is a 400, not a crash.
    resp = receive(keeper_client, line(soda, "999999999", "1"))
    assert resp.status_code == 400 and "qty" in resp.json()["lines"][0]

    # Nor a cost per sale unit that does not fit numeric(14,2): a factor below 1 raises it.
    gram = make_product(
        "kg", purchase_unit=Unit.objects.get(code="litre"), conversion_factor=Decimal("0.001")
    )
    resp = receive(keeper_client, line(gram, "1", "999999999999.99"))
    assert resp.status_code == 400 and "unit_cost" in resp.json()["lines"][0]
