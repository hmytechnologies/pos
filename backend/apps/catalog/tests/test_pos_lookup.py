"""What the till sees when it scans or searches: price and stock, never cost."""

from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.accounts.tests.conftest import UserFactory, login_client
from apps.catalog.models import Barcode, Product, Unit
from apps.inventory.services import record_opening_stock
from apps.inventory.testing import assert_ledger_balanced

URL = "/api/products/by-barcode"


@pytest.fixture
def cashier_client(make_user: UserFactory) -> APIClient:
    return login_client(make_user("cashier"))


@pytest.fixture
def sugar(db: None) -> Product:
    p = Product.objects.create(
        sku="SUG-1KG",
        name="Sugar 1kg",
        unit=Unit.objects.get(code="piece"),
        retail_price=Decimal("2500"),
        last_cost=Decimal("2000"),
    )
    Barcode.objects.create(product=p, code="6001234567890")
    return p


@pytest.mark.django_db
def test_scan_finds_product_with_price_and_stock(cashier_client, sugar, owner):
    record_opening_stock(owner, sugar, Decimal("12"))
    resp = cashier_client.get(URL, {"code": "6001234567890"})
    assert resp.status_code == 200, resp.content
    assert resp.json() == {
        "id": sugar.pk,
        "sku": "SUG-1KG",
        "name": "Sugar 1kg",
        "unit_code": "piece",
        "allows_fraction": False,
        "retail_price": "2500.00",
        "wholesale_price": None,
        "tax_category": "standard",
        "barcodes": ["6001234567890"],
        "stock_qty": "12.000",
        "low_stock": False,
        "image": None,
    }  # no cost
    assert_ledger_balanced()


@pytest.mark.django_db
def test_scanner_whitespace_is_ignored(cashier_client, sugar):
    assert cashier_client.get(URL, {"code": " 6001234567890 "}).json()["id"] == sugar.pk


@pytest.mark.django_db
def test_unknown_barcode_is_not_found(cashier_client, sugar):
    resp = cashier_client.get(URL, {"code": "6009999999999"})
    assert resp.status_code == 404
    assert resp.json() == {"detail": "Not found."}


@pytest.mark.django_db
def test_barcode_must_match_exactly(cashier_client, sugar):
    assert cashier_client.get(URL, {"code": "600123456789"}).status_code == 404  # prefix
    assert cashier_client.get(URL, {"code": "SUG-1KG"}).status_code == 404  # SKU, not barcode


@pytest.mark.django_db
def test_inactive_product_is_not_found(cashier_client, sugar):
    sugar.is_active = False
    sugar.save()
    assert cashier_client.get(URL, {"code": "6001234567890"}).status_code == 404


@pytest.mark.django_db
def test_missing_code_is_rejected(cashier_client):
    assert cashier_client.get(URL).status_code == 400


@pytest.mark.django_db
def test_search_shows_price_and_stock(cashier_client, sugar, owner):
    salt = Product.objects.create(
        sku="SALT",
        name="Sugar-free salt",
        unit=Unit.objects.get(code="kg"),
        retail_price=Decimal("800"),
        last_cost=Decimal("500"),
    )
    record_opening_stock(owner, salt, Decimal("3.250"))
    results = cashier_client.get("/api/products/search", {"q": "sugar"}).json()
    by_sku = {r["sku"]: r for r in results}
    assert by_sku["SUG-1KG"]["stock_qty"] == "0.000"  # never stocked
    assert by_sku["SUG-1KG"]["retail_price"] == "2500.00"
    assert by_sku["SALT"]["stock_qty"] == "3.250"
    assert all("last_cost" not in r for r in results)
    assert_ledger_balanced()
