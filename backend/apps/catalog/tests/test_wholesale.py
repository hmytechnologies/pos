"""Wholesale price on the product (M17)."""

import pytest
from rest_framework.test import APIClient

from apps.catalog.tests.test_products import payload
from apps.store.models import AuditLog


@pytest.mark.django_db
def test_a_product_has_an_optional_wholesale_price(owner_client: APIClient):
    plain = owner_client.post("/api/products", payload(), format="json")
    assert plain.status_code == 201, plain.content
    assert plain.json()["wholesale_price"] is None
    resp = owner_client.post(
        "/api/products",
        payload(sku="RICE-5", name="Rice 5kg", barcodes=[], wholesale_price="2200"),
        format="json",
    )
    assert resp.status_code == 201, resp.content
    assert resp.json()["wholesale_price"] == "2200.00"
    found = owner_client.get("/api/products/search", {"q": "RICE-5"}).json()
    assert found[0]["wholesale_price"] == "2200.00"


@pytest.mark.django_db
def test_a_negative_wholesale_price_is_refused_and_zero_needs_confirmation(
    owner_client: APIClient,
):
    neg = owner_client.post("/api/products", payload(wholesale_price="-1"), format="json")
    assert neg.status_code == 400 and "wholesale_price" in neg.json()
    zero = owner_client.post("/api/products", payload(wholesale_price="0"), format="json")
    assert zero.status_code == 400 and "wholesale_price" in zero.json()
    ok = owner_client.post(
        "/api/products", payload(wholesale_price="0", confirm_zero_price=True), format="json"
    )
    assert ok.status_code == 201, ok.content


@pytest.mark.django_db
def test_wholesale_price_changes_write_history_and_audit(owner_client: APIClient, owner):
    pid = owner_client.post("/api/products", payload(), format="json").json()["id"]
    url = f"/api/products/{pid}"
    for value in ("2300", "2200", "2200", None):
        resp = owner_client.patch(url, {"wholesale_price": value}, format="json")
        assert resp.status_code == 200, resp.content
    owner_client.patch(url, {"retail_price": "2600"}, format="json")  # retail only
    rows = owner_client.get(f"{url}/price-history").json()
    assert [(r["field"], r["old_value"], r["new_value"]) for r in reversed(rows)] == [
        ("wholesale_price", None, "2300.00"),
        ("wholesale_price", "2300.00", "2200.00"),
        ("wholesale_price", "2200.00", None),
        ("retail_price", "2500.00", "2600.00"),
    ]
    assert all(r["username"] == owner.username for r in rows)
    first = AuditLog.objects.filter(action="product.update", object_id=pid).order_by("id").first()
    assert first is not None and first.before is not None and first.after is not None
    assert (first.before["wholesale_price"], first.after["wholesale_price"]) == (None, "2300.00")
