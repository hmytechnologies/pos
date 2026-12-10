from decimal import Decimal

import pytest

from apps.sales.models import Sale
from apps.sales.receipt import build_receipt
from apps.store.models import AuditLog, Setting, Store

from .conftest import body, pay

pytestmark = pytest.mark.django_db

FISCAL_WORDS = ("verification", "qr", "fiscal_receipt", "fiscal_status", "fiscal_response")


def sell(
    till_client, stocked, *, tax="standard", price="1150", name=None, qty="2", tendered="5000"
):
    kwargs = {"retail_price": Decimal(price), "tax_category": tax}
    if name:
        kwargs["name"] = name
    product = stocked(**kwargs)
    resp = pay(till_client, body((product, qty), tendered=tendered))
    assert resp.status_code == 201, resp.content
    return resp.json()["id"]


def test_receipt_shows_everything_for_the_paper(till_client, cashier, stocked):
    store = Store.load()
    store.trading_name, store.address, store.tin, store.vrn = (
        "Duka",
        "Stone Town",
        "123456789",
        "40-001",
    )
    store.save()
    Setting.objects.update_or_create(pk=1, defaults={"receipt_footer": "Thank you"})
    sale_id = sell(till_client, stocked)

    resp = till_client.get(f"/api/sales/{sale_id}/receipt")

    assert resp.status_code == 200
    r = resp.json()
    assert r["notice"] == "NOT A FISCAL RECEIPT"
    assert r["copy_label"] == ""
    assert (r["store_name"], r["address"], r["tin"], r["vrn"]) == (
        "Duka",
        "Stone Town",
        "123456789",
        "40-001",
    )
    assert r["footer"] == "Thank you"
    assert r["sale_number"] == "ZNZ1-000001"
    assert len(r["issued_at"]) == 16 and r["issued_at"][2] == "/" and r["issued_at"][13] == ":"
    assert r["cashier"] == cashier.username
    assert r["price_tier"] == "retail"
    assert r["lines"][0]["qty"] == "2.000"
    assert r["lines"][0]["line_total"] == "2300.00"
    assert r["vat"][0]["vat"] == "300.00"
    assert r["total"] == "2300.00"
    assert r["payments"][0]["method"] == "cash"
    assert r["payments"][0]["tendered"] == "5000.00"
    assert r["change_due"] == "2700.00"


def test_receipt_has_no_fiscal_marks(till_client, stocked):
    sale_id = sell(till_client, stocked)
    text = till_client.get(f"/api/sales/{sale_id}/receipt").content.decode().lower()
    assert not [w for w in FISCAL_WORDS if w in text]


def test_issued_at_is_eat(till_client, stocked):
    sale_id = sell(till_client, stocked)
    sale = Sale.objects.get(pk=sale_id)
    shown = build_receipt(sale).issued_at
    assert shown == (sale.created_at + __import__("datetime").timedelta(hours=3)).strftime(
        "%d/%m/%Y %H:%M"
    )


def test_zero_rated_sale_shows_zero_vat(till_client, stocked):
    sale_id = sell(till_client, stocked, tax="zero_rated", price="500", qty="1")
    r = till_client.get(f"/api/sales/{sale_id}/receipt").json()
    assert r["vat_total"] == "0.00"
    assert all(group["vat"] == "0.00" for group in r["vat"])


def test_long_product_name_is_returned_whole(till_client, stocked):
    name = "Extra long product name " * 6
    sale_id = sell(till_client, stocked, name=name.strip()[:200])
    r = till_client.get(f"/api/sales/{sale_id}/receipt").json()
    assert r["lines"][0]["name"] == name.strip()[:200]


def test_reprint_is_marked_copy_and_audited(till_client, cashier, stocked):
    sale_id = sell(till_client, stocked)

    first = till_client.get(f"/api/sales/{sale_id}/receipt").json()
    assert not AuditLog.objects.filter(action="sale.reprint").exists()

    resp = till_client.post(f"/api/sales/{sale_id}/receipt/reprint")

    assert resp.status_code == 200
    copy = resp.json()
    assert copy["copy_label"] == "COPY"
    assert {**copy, "copy_label": ""} == first
    entry = AuditLog.objects.get(action="sale.reprint")
    assert (entry.actor, entry.object_type, entry.object_id) == (cashier, "sale", str(sale_id))


def test_unknown_sale_is_404(till_client):
    assert till_client.get("/api/sales/999/receipt").status_code == 404
    assert till_client.post("/api/sales/999/receipt/reprint").status_code == 404
    assert not AuditLog.objects.filter(action="sale.reprint").exists()


def test_receipt_is_unchanged_by_later_price_change(till_client, stocked):
    product = stocked(retail_price=Decimal("1150"))
    sale_id = pay(till_client, body((product, "1"))).json()["id"]
    before = till_client.get(f"/api/sales/{sale_id}/receipt").json()
    product.retail_price = Decimal("9999")
    product.save()
    assert till_client.get(f"/api/sales/{sale_id}/receipt").json() == before
