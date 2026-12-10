import pytest
from rest_framework.test import APIClient

from apps.accounts.tests.conftest import UserFactory, login_client
from apps.catalog.models import Category, PriceHistory, Product, Unit
from apps.store.models import AuditLog


def payload(**over: object) -> dict[str, object]:
    body: dict[str, object] = {
        "sku": "SUG-1KG",
        "name": "Sugar 1kg",
        "unit": Unit.objects.get(code="piece").pk,
        "last_cost": "2000.00",
        "retail_price": "2500.00",
        "tax_category": "standard",
        "min_stock": "5",
        "barcodes": ["6001234567890"],
    }
    body.update(over)
    return body


@pytest.fixture
def keeper_client(make_user: UserFactory) -> APIClient:
    return login_client(make_user("stock_keeper"))


@pytest.fixture
def cashier_client(make_user: UserFactory) -> APIClient:
    return login_client(make_user("cashier"))


@pytest.mark.django_db
@pytest.mark.parametrize("who", ["owner_client", "keeper_client"])
def test_owner_and_stock_keeper_create_and_find_product(who: str, request: pytest.FixtureRequest):
    c: APIClient = request.getfixturevalue(who)
    cat = Category.objects.create(name="Groceries")
    resp = c.post("/api/products", payload(category=cat.pk), format="json")
    assert resp.status_code == 201, resp.content
    body = resp.json()
    assert body["retail_price"] == "2500.00" and body["last_cost"] == "2000.00"
    assert body["barcodes"] == ["6001234567890"] and body["category_name"] == "Groceries"
    listed = c.get("/api/products", {"q": "sugar"}).json()
    assert [p["sku"] for p in listed["results"]] == ["SUG-1KG"]
    assert [p["sku"] for p in c.get("/api/products/search", {"q": "6001234567890"}).json()] == [
        "SUG-1KG"
    ]
    assert AuditLog.objects.filter(action="product.create", object_id=body["id"]).exists()


@pytest.mark.django_db
def test_cashier_cannot_manage_products(cashier_client: APIClient):
    assert cashier_client.post("/api/products", payload(), format="json").status_code == 403
    assert cashier_client.get("/api/products").status_code == 403
    assert cashier_client.get("/api/units").status_code == 403
    assert cashier_client.get("/api/products/1").status_code == 403
    assert cashier_client.get("/api/products/1/price-history").status_code == 403


@pytest.mark.django_db
def test_anonymous_cannot_search(client: APIClient):
    assert client.get("/api/products/search", {"q": "a"}).status_code in (401, 403)


@pytest.mark.django_db
def test_duplicate_sku_names_clashing_product(owner_client: APIClient):
    owner_client.post("/api/products", payload(), format="json")
    resp = owner_client.post("/api/products", payload(barcodes=[], sku="sug-1kg"), format="json")
    assert resp.status_code == 400
    assert "Sugar 1kg" in resp.json()["sku"][0]
    assert Product.objects.count() == 1


@pytest.mark.django_db
def test_duplicate_barcode_across_products_names_clashing_product(owner_client: APIClient):
    owner_client.post("/api/products", payload(), format="json")
    resp = owner_client.post("/api/products", payload(sku="RICE"), format="json")
    assert resp.status_code == 400
    assert "Sugar 1kg" in resp.json()["barcodes"][0]
    assert Product.objects.count() == 1


@pytest.mark.django_db
def test_duplicate_barcode_in_same_request_rejected(owner_client: APIClient):
    resp = owner_client.post("/api/products", payload(barcodes=["1", "1"]), format="json")
    assert resp.status_code == 400 and "barcodes" in resp.json()


@pytest.mark.django_db
@pytest.mark.parametrize("field", ["retail_price", "last_cost", "min_stock"])
def test_negative_amounts_rejected(owner_client: APIClient, field: str):
    resp = owner_client.post("/api/products", payload(**{field: "-1"}), format="json")
    assert resp.status_code == 400 and field in resp.json()


@pytest.mark.django_db
def test_zero_price_needs_confirmation(owner_client: APIClient):
    resp = owner_client.post("/api/products", payload(retail_price="0"), format="json")
    assert resp.status_code == 400 and "retail_price" in resp.json()
    ok = owner_client.post(
        "/api/products", payload(retail_price="0", confirm_zero_price=True), format="json"
    )
    assert ok.status_code == 201
    pid = ok.json()["id"]
    owner_client.patch(f"/api/products/{pid}", {"retail_price": "10"}, format="json")
    again = owner_client.patch(f"/api/products/{pid}", {"retail_price": "0"}, format="json")
    assert again.status_code == 400


@pytest.mark.django_db
def test_price_and_cost_changes_write_history(owner_client: APIClient, owner):
    pid = owner_client.post("/api/products", payload(), format="json").json()["id"]
    assert PriceHistory.objects.count() == 0
    resp = owner_client.patch(
        f"/api/products/{pid}", {"retail_price": "2800", "last_cost": "2100"}, format="json"
    )
    assert resp.status_code == 200 and resp.json()["retail_price"] == "2800.00"
    owner_client.patch(f"/api/products/{pid}", {"name": "Sugar"}, format="json")  # no change
    owner_client.patch(f"/api/products/{pid}", {"retail_price": "2800"}, format="json")
    rows = owner_client.get(f"/api/products/{pid}/price-history").json()
    assert {(r["field"], r["old_value"], r["new_value"]) for r in rows} == {
        ("retail_price", "2500.00", "2800.00"),
        ("last_cost", "2000.00", "2100.00"),
    }
    assert all(r["username"] == owner.username and r["created_at"] for r in rows)


@pytest.mark.django_db
def test_update_barcodes_replaces_set_and_checks_clash(owner_client: APIClient):
    a = owner_client.post("/api/products", payload(), format="json").json()["id"]
    owner_client.post(
        "/api/products", payload(sku="B", name="Beans", barcodes=["222"]), format="json"
    )
    bad = owner_client.patch(f"/api/products/{a}", {"barcodes": ["222"]}, format="json")
    assert bad.status_code == 400 and "Beans" in bad.json()["barcodes"][0]
    ok = owner_client.patch(
        f"/api/products/{a}", {"barcodes": ["6001234567890", "333"]}, format="json"
    )
    assert ok.json()["barcodes"] == ["6001234567890", "333"]
    ok = owner_client.patch(f"/api/products/{a}", {"barcodes": ["333"]}, format="json")
    assert ok.json()["barcodes"] == ["333"]


@pytest.mark.django_db
def test_deactivated_hidden_from_search_but_listed_as_inactive(owner_client: APIClient):
    pid = owner_client.post("/api/products", payload(), format="json").json()["id"]
    owner_client.patch(f"/api/products/{pid}", {"is_active": False}, format="json")
    assert owner_client.get("/api/products/search", {"q": "sugar"}).json() == []
    assert owner_client.get("/api/products").json()["count"] == 0
    inactive = owner_client.get("/api/products", {"status": "inactive"}).json()
    assert [p["id"] for p in inactive["results"]] == [pid]
    assert owner_client.get("/api/products", {"status": "all"}).json()["count"] == 1


@pytest.mark.django_db
def test_search_responses_never_carry_cost_for_cashier(
    owner_client: APIClient, cashier_client: APIClient
):
    owner_client.post("/api/products", payload(), format="json")
    rows = cashier_client.get("/api/products/search", {"q": "sugar"}).json()
    assert len(rows) == 1
    assert rows[0]["retail_price"] == "2500.00"
    assert "last_cost" not in rows[0] and "cost" not in rows[0]
    assert "2000" not in str(rows)


@pytest.mark.django_db
def test_search_ranks_exact_barcode_then_sku_first(owner_client: APIClient):
    owner_client.post(
        "/api/products", payload(sku="X1", name="Salt 1", barcodes=["555"]), format="json"
    )
    owner_client.post(
        "/api/products", payload(sku="555", name="Other 555", barcodes=[]), format="json"
    )
    owner_client.post(
        "/api/products", payload(sku="X3", name="Sea 555 salt", barcodes=[]), format="json"
    )
    names = [r["name"] for r in owner_client.get("/api/products/search", {"q": "555"}).json()]
    assert names == ["Salt 1", "Other 555", "Sea 555 salt"]


@pytest.mark.django_db
def test_search_without_query_browses_active_products_by_name(owner_client: APIClient):
    for sku, name in [("B", "Bread"), ("A", "Apples"), ("C", "Cola")]:
        owner_client.post("/api/products", payload(sku=sku, name=name, barcodes=[]), format="json")
    Product.objects.filter(sku="C").update(is_active=False)
    for params in ({}, {"q": ""}, {"q": "  "}):
        rows = owner_client.get("/api/products/search", params).json()
        assert [r["name"] for r in rows] == ["Apples", "Bread"], params
    one = owner_client.get("/api/products/search", {"limit": 1}).json()
    assert [r["name"] for r in one] == ["Apples"]
    assert owner_client.get("/api/products/search", {"limit": 101}).status_code == 400


@pytest.mark.django_db
def test_categories_unique_case_insensitive_and_renamable(owner_client: APIClient):
    r = owner_client.post("/api/categories", {"name": "Drinks"}, format="json")
    assert r.status_code == 201
    assert (
        owner_client.post("/api/categories", {"name": "drinks"}, format="json").status_code == 400
    )
    ren = owner_client.patch(
        f"/api/categories/{r.json()['id']}", {"name": "Beverages"}, format="json"
    )
    assert ren.json()["name"] == "Beverages"


@pytest.mark.django_db
def test_units_seeded(owner_client: APIClient):
    units = {u["code"]: u["allows_fraction"] for u in owner_client.get("/api/units").json()}
    assert units == {"piece": False, "kg": True, "litre": True, "box": False, "carton": False}
