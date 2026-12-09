import datetime as dt
import statistics
import time
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.core.dates import today_eat
from apps.sales import services
from apps.store.models import AuditLog, Jurisdiction, Store
from apps.tax.models import TaxRate
from apps.tax.services import add_rate

URL = "/api/cart/quote"


def quote(c: APIClient, *lines: tuple[object, str]):
    body = {"lines": [{"product": getattr(p, "pk", p), "qty": q} for p, q in lines]}
    return c.post(URL, body, format="json")


@pytest.mark.django_db
def test_spec_example_zanzibar_standard(cashier_client, make_product):
    p = make_product(retail_price=Decimal("1150"), tax_category="standard")
    resp = quote(cashier_client, (p, "2"))
    assert resp.status_code == 200, resp.content
    body = resp.json()
    assert body["subtotal"] == "2300.00"
    assert body["discount_total"] == "0.00"
    assert body["sale_discount"] == "0.00"
    assert body["total"] == "2300.00"
    assert body["vat_total"] == "300.00"
    assert body["vat"] == [
        {"tax_category": "standard", "rate": "15.0000", "gross": "2300.00", "vat": "300.00"}
    ]
    [line] = body["lines"]
    assert line == {
        "product": p.pk,
        "sku": p.sku,
        "name": p.name,
        "unit_code": "piece",
        "allows_fraction": False,
        "qty": "2.000",
        "price_tier": "retail",
        "falls_back": False,
        "list_price": "1150.00",
        "unit_price": "1150.00",
        "tax_category": "standard",
        "tax_rate": "15.0000",
        "line_total": "2300.00",
        "line_discount": "0.00",
        "sale_discount_share": "0.00",
        "net_total": "2300.00",
    }  # never cost


@pytest.mark.django_db
def test_mixed_categories_vat_only_on_standard(cashier_client, make_product):
    std = make_product(retail_price=Decimal("1150"), tax_category="standard")
    zero = make_product(retail_price=Decimal("500"), tax_category="zero_rated")
    exempt = make_product(retail_price=Decimal("700"), tax_category="exempt")
    body = quote(cashier_client, (exempt, "1"), (std, "1"), (zero, "2")).json()
    assert [(g["tax_category"], g["gross"], g["vat"]) for g in body["vat"]] == [
        ("standard", "1150.00", "150.00"),
        ("zero_rated", "1000.00", "0.00"),
        ("exempt", "700.00", "0.00"),
    ]
    assert body["total"] == "2850.00" and body["vat_total"] == "150.00"
    assert [line["line_total"] for line in body["lines"]] == ["700.00", "1150.00", "1000.00"]


@pytest.mark.django_db
def test_fractional_kg_line_rounds_to_whole_tzs(cashier_client, make_product):
    rice = make_product(unit="kg", retail_price=Decimal("4500"))
    body = quote(cashier_client, (rice, "0.355")).json()
    assert body["lines"][0]["qty"] == "0.355"
    assert body["lines"][0]["line_total"] == "1598.00"
    assert body["total"] == "1598.00"


@pytest.mark.django_db
def test_mainland_store_uses_mainland_rate(cashier_client, make_product):
    store = Store.load()
    store.jurisdiction = Jurisdiction.TZ_MAINLAND
    store.save()
    p = make_product(retail_price=Decimal("1180"))
    body = quote(cashier_client, (p, "1")).json()
    assert body["vat"][0]["rate"] == "18.0000" and body["vat_total"] == "180.00"


@pytest.mark.django_db
def test_rate_follows_the_eat_date(cashier_client, make_product, owner, monkeypatch):
    p = make_product(retail_price=Decimal("1160"))
    start = today_eat() + dt.timedelta(days=1)
    add_rate(
        owner, jurisdiction="ZNZ", category="standard", rate=Decimal("16"), effective_from=start
    )
    assert quote(cashier_client, (p, "1")).json()["vat_total"] == "151.30"  # 15% today
    monkeypatch.setattr("apps.sales.services.today_eat", lambda: start)
    assert quote(cashier_client, (p, "1")).json()["vat_total"] == "160.00"  # 16% from start


@pytest.mark.django_db
def test_missing_rate_is_a_conflict_not_zero(cashier_client, make_product):
    p = make_product(tax_category="special")
    TaxRate.objects.filter(jurisdiction="ZNZ", category="special").delete()
    resp = quote(cashier_client, (p, "1"))
    assert resp.status_code == 409
    assert "special" in resp.json()["detail"]


@pytest.mark.django_db
def test_line_errors_point_at_the_line(cashier_client, make_product):
    ok = make_product()
    piece = make_product(name="Soap")
    gone = make_product(name="Old soap", is_active=False)
    resp = quote(cashier_client, (ok, "1"), (piece, "1.5"), (gone, "1"), (999_999, "1"), (ok, "0"))
    assert resp.status_code == 400
    assert resp.json()["lines"] == {  # keyed by line index, failing lines only (as DRF does)
        "1": {"qty": ["Soap is counted in whole piece; no fractions."]},
        "2": {"product": ["Old soap is no longer sold."]},
        "3": {"product": ["Product not found."]},
        "4": {"qty": ["Quantity must be greater than zero."]},
    }


@pytest.mark.django_db
@pytest.mark.parametrize("qty", ["-1", "1.2345", "abc"])
def test_bad_qty_rejected_by_schema(cashier_client, make_product, qty):
    p = make_product(unit="kg")
    resp = quote(cashier_client, (p, qty))
    assert resp.status_code == 400
    assert "qty" in resp.json()["lines"]["0"]


@pytest.mark.django_db
def test_kg_takes_three_decimals(cashier_client, make_product):
    p = make_product(unit="kg", retail_price=Decimal("1000"))
    assert quote(cashier_client, (p, "1.255")).json()["total"] == "1255.00"


@pytest.mark.django_db
def test_empty_cart_quotes_zero(cashier_client):
    body = cashier_client.post(URL, {"lines": []}, format="json").json()
    assert body == {
        "price_tier": "retail",
        "lines": [],
        "subtotal": "0.00",
        "sale_discount": "0.00",
        "discount_total": "0.00",
        "vat": [],
        "vat_total": "0.00",
        "total": "0.00",
    }


@pytest.mark.django_db
def test_too_many_lines_rejected(cashier_client, make_product):
    p = make_product()
    lines = [(p, "1")] * (services.MAX_LINES + 1)
    assert quote(cashier_client, *lines).status_code == 400


@pytest.mark.django_db
def test_quote_changes_nothing(cashier_client, make_product):
    p = make_product()
    audit_before = AuditLog.objects.count()
    assert quote(cashier_client, (p, "3")).status_code == 200
    assert AuditLog.objects.count() == audit_before
    assert not p.movements.exists()


def _big_cart(make_product, n: int) -> list[tuple[object, str]]:
    cats = ["standard", "special", "zero_rated", "exempt", "non_vat"]
    return [
        (make_product(tax_category=cats[i % 5], retail_price=Decimal(100 + i)), "2")
        for i in range(n)
    ]


@pytest.mark.django_db
def test_quote_query_count_does_not_grow_with_lines(
    cashier_client, make_product, django_assert_max_num_queries
):
    cart = _big_cart(make_product, 50)
    quote(cashier_client, *cart[:1])  # warm the session row
    # session + user, products, store, one rate per category (5), session save (3)
    with django_assert_max_num_queries(12):
        assert quote(cashier_client, *cart).status_code == 200


@pytest.mark.django_db
def test_quote_p95_under_one_second(cashier_client, make_product):
    cart = _big_cart(make_product, 50)
    timings = []
    for _ in range(20):
        start = time.perf_counter()
        assert quote(cashier_client, *cart).status_code == 200
        timings.append(time.perf_counter() - start)
    p95 = statistics.quantiles(timings, n=20)[-1]
    assert p95 < 1.0, f"p95 was {p95:.3f}s"
