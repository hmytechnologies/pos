import codecs
import csv
import io
import time
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.accounts.tests.conftest import UserFactory, login_client
from apps.catalog import csv_import
from apps.catalog.models import Barcode, Category, Product, Unit
from apps.inventory.models import StockBalance, StockMovement
from apps.inventory.testing import assert_ledger_balanced
from apps.store.models import AuditLog

FIXTURES = Path(__file__).parent / "fixtures"
PREVIEW = "/api/products/import/preview"
CONFIRM = "/api/products/import/confirm"
HEADER = "sku,name,barcodes,category,unit,retail_price,cost,tax_category,min_stock,opening_qty"
LABELS = [
    "SKU",
    "Product name",
    "Barcodes",
    "Category",
    "Unit",
    "Retail price (TZS)",
    "Cost (TZS)",
    "Tax category",
    "Low-stock level",
    "Opening stock",
]


def upload(data: bytes | str, name: str = "products.csv") -> SimpleUploadedFile:
    raw = data.encode() if isinstance(data, str) else data
    return SimpleUploadedFile(name, raw, content_type="text/csv")


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def post(c: APIClient, url: str, data: bytes | str, **extra: object) -> Any:
    return c.post(url, {"file": upload(data), **extra}, format="multipart")


def errors_by_row(body: dict[str, Any]) -> dict[int, set[tuple[str, str]]]:
    out: dict[int, set[tuple[str, str]]] = {}
    for e in body["errors"]:
        out.setdefault(e["row"], set()).add((e["column"], e["message"]))
    return out


def columns_by_row(body: dict[str, Any]) -> dict[int, set[str]]:
    return {row: {c for c, _ in errs} for row, errs in errors_by_row(body).items()}


@pytest.fixture(autouse=True)
def ledger_balanced(db: None) -> Any:
    yield
    assert_ledger_balanced()


@pytest.fixture
def existing() -> None:
    old = Product.objects.create(
        sku="old-sku",
        name="Old product",
        unit=Unit.objects.get(code="piece"),
        retail_price=Decimal(1),
        last_cost=Decimal(1),
    )
    Barcode.objects.create(product=old, code="8000000000001")


# -- template ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_template_downloads_header_and_examples(owner_client: APIClient):
    resp = owner_client.get("/api/products/import/template")
    assert resp.status_code == 200
    assert resp["Content-Type"].startswith("text/csv")
    assert "attachment" in resp["Content-Disposition"]
    rows = list(csv.DictReader(io.StringIO(resp.content.decode())))
    assert list(rows[0]) == LABELS
    assert len(rows) == 2 and all(r["SKU"].startswith("EXAMPLE-") for r in rows)


@pytest.mark.django_db
def test_columns_document_every_template_column(owner_client: APIClient):
    cols = owner_client.get("/api/products/import/columns").json()
    assert [c["name"] for c in cols] == HEADER.split(",")
    assert [c["label"] for c in cols] == LABELS
    required = {c["name"] for c in cols if c["required"]}
    assert required == {"sku", "name", "unit", "retail_price", "tax_category"}
    assert all(c["description"] and c["example"] for c in cols)


@pytest.mark.django_db
def test_the_template_itself_imports_nothing(owner_client: APIClient):
    body = post(owner_client, PREVIEW, csv_import.template_csv()).json()
    assert body["valid_count"] == 0 and body["skipped_count"] == 2
    assert {e["column"] for e in body["errors"]} == {"sku"}


# -- preview ----------------------------------------------------------------------------


@pytest.mark.django_db
def test_preview_shows_valid_rows_and_saves_nothing(owner_client: APIClient):
    resp = post(owner_client, PREVIEW, fixture("import_valid.csv"))
    assert resp.status_code == 200, resp.content
    body = resp.json()
    assert body["total_rows"] == 4  # the blank ",,,," row is ignored
    assert body["valid_count"] == 4 and body["skipped_count"] == 0 and body["errors"] == []
    assert body["new_categories"] == ["Groceries", "Household"]
    sugar, rice, soap, water = body["rows"]
    assert sugar == {
        "row": 2,
        "sku": "SUG-1KG",
        "name": "Sugar 1kg",
        "barcodes": ["6001234567890", "6001234567891"],
        "category": "Groceries",
        "unit": "piece",
        "retail_price": "2500.00",
        "cost": "2000.00",
        "tax_category": "standard",
        "min_stock": "5.000",
        "opening_qty": "50.000",
    }
    assert rice["name"] == "Rice, loose" and rice["opening_qty"] == "25.250"
    assert soap["cost"] == "0.00" and soap["min_stock"] == "0.000" and soap["opening_qty"] is None
    assert water["category"] is None and water["opening_qty"] is None
    assert not Product.objects.exists()
    assert not Category.objects.exists()
    assert not StockMovement.objects.exists()


@pytest.mark.django_db
@pytest.mark.usefixtures("existing")
def test_preview_flags_each_bad_row_with_row_column_and_message(owner_client: APIClient):
    body = post(owner_client, PREVIEW, fixture("import_errors.csv")).json()
    assert [r["sku"] for r in body["rows"]] == ["OK-1"]
    assert body["total_rows"] == 17 and body["skipped_count"] == 16
    cols = columns_by_row(body)
    msgs = errors_by_row(body)
    assert 2 not in cols
    # duplicate SKUs in the file, either case: both rows flagged, naming the other
    assert ("sku", "The same SKU is also in row 4.") in msgs[3]
    assert ("sku", "The same SKU is also in row 3.") in msgs[4]
    # duplicate barcodes in the file
    assert ("barcodes", "Barcode 7002 is also in row 6.") in msgs[5]
    assert ("barcodes", "Barcode 7002 is also in row 5.") in msgs[6]
    # against existing products, naming them
    assert ("sku", "SKU already belongs to Old product.") in msgs[7]
    assert ("barcodes", "Barcode 8000000000001 already belongs to Old product.") in msgs[8]
    assert cols[9] == {"tax_category"}
    assert cols[10] == {"unit"}
    assert cols[11] == {"retail_price", "cost"}  # "12,500" and "abc" are not numbers
    assert msgs[12] == {("opening_qty", "piece is counted in whole numbers.")}
    assert msgs[13] == {("retail_price", "Cannot be negative.")}
    assert msgs[14] == {("sku", "Required."), ("tax_category", "Required.")}
    assert cols[15] == {"barcodes"}  # Excel's 6.00123E+12
    assert msgs[16] == {
        ("retail_price", 'Price is 0. Tick "Allow zero retail prices" to import it.')
    }
    assert cols[17] == {"sku"}  # the template's example row
    assert cols[18] == {""}  # more values than columns
    assert [e["row"] for e in body["errors"]] == sorted(e["row"] for e in body["errors"])


@pytest.mark.django_db
def test_bom_crlf_and_loose_header_spelling_are_accepted(owner_client: APIClient):
    raw = fixture("import_bom_crlf.csv")
    assert raw.startswith(codecs.BOM_UTF8) and b"\r\n" in raw
    resp = post(owner_client, PREVIEW, fixture("import_bom_crlf.csv"))
    assert resp.status_code == 200, resp.content
    body = resp.json()
    assert body["errors"] == []
    assert [(r["sku"], r["name"], r["opening_qty"]) for r in body["rows"]] == [
        ("BOM-1", "Café latte", "12.000"),
        ("BOM-2", "Tea", "1.500"),
    ]


@pytest.mark.django_db
def test_template_headers_and_column_names_both_import(owner_client: APIClient):
    row = "A-1,Sugar,,,piece,100,,standard,,"
    for header in (",".join(LABELS), HEADER):
        body = post(owner_client, PREVIEW, f"{header}\n{row}\n").json()
        assert body["valid_count"] == 1, body
        assert body["rows"][0]["retail_price"] == "100.00"


@pytest.mark.django_db
def test_zero_price_is_imported_when_confirmed(owner_client: APIClient):
    data = f"{HEADER}\nZ-1,Free bag,,,piece,0,,non_vat,,\n"
    body = post(owner_client, PREVIEW, data, confirm_zero_price="true").json()
    assert body["valid_count"] == 1, body["errors"]


@pytest.mark.django_db
def test_opening_qty_needs_receive_stock(make_user: UserFactory):
    user = make_user("stock_keeper", permission_revokes=["receive_stock"])
    c = login_client(user)
    data = (
        f"{HEADER}\nA-1,With stock,,,piece,100,,standard,,5\nA-2,No stock,,,piece,100,,standard,,\n"
    )
    body = post(c, PREVIEW, data).json()
    assert [r["sku"] for r in body["rows"]] == ["A-2"]
    assert body["errors"] == [
        {
            "row": 2,
            "column": "opening_qty",
            "message": "Opening stock needs the receive_stock permission.",
        }
    ]


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("data", "fragment"),
    [
        (b"", "empty"),
        (HEADER.encode() + b"\n,,,,,,,,,\n", "no product rows"),
        (b"sku,name,unit,retail_price\nA,B,piece,1\n", "Tax category"),
        (f"{HEADER},colour\n".encode(), "Unknown column(s): colour"),
        (b"sku,SKU,name,unit,retail_price,tax_category\n", "listed twice: SKU"),
        (HEADER.encode() + "\nA,Caf\xe9,,,piece,1,,standard,,\n".encode("latin-1"), "UTF-8"),
        (HEADER.encode() + b"\nA,Sugar\x00,,,piece,1,,standard,,\n", "NUL"),
    ],
)
def test_unreadable_files_are_refused(owner_client: APIClient, data: bytes, fragment: str):
    resp = post(owner_client, PREVIEW, data)
    assert resp.status_code == 400
    assert fragment in resp.json()["file"][0]


@pytest.mark.django_db
def test_too_many_rows_is_refused(owner_client: APIClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(csv_import, "MAX_ROWS", 2)
    data = HEADER + "".join(f"\nS{i},N,,,piece,1,,standard,," for i in range(3))
    resp = post(owner_client, PREVIEW, data)
    assert resp.status_code == 400 and "more than 2 rows" in resp.json()["file"][0]


@pytest.mark.django_db
def test_upload_without_a_file_is_refused(owner_client: APIClient):
    assert owner_client.post(PREVIEW, {}, format="multipart").status_code == 400


# -- confirm ----------------------------------------------------------------------------


@pytest.mark.django_db
def test_confirm_creates_products_categories_barcodes_and_opening_stock(
    owner_client: APIClient,
):
    resp = post(owner_client, CONFIRM, fixture("import_valid.csv"))
    assert resp.status_code == 201, resp.content
    body = resp.json()
    assert body["created_count"] == 4 and body["skipped_count"] == 0
    assert body["opening_movements"] == 2
    assert [(p["row"], p["sku"]) for p in body["products"]] == [
        (2, "SUG-1KG"),
        (3, "RICE-KG"),
        (4, "SOAP-1"),
        (5, "WATER-1"),
    ]
    assert sorted(Category.objects.values_list("name", flat=True)) == ["Groceries", "Household"]
    sugar = Product.objects.get(sku="SUG-1KG")
    rice = Product.objects.get(sku="RICE-KG")
    assert sugar.category == rice.category and sugar.category is not None
    assert sugar.last_cost == Decimal("2000") and sugar.min_stock == 5 and sugar.is_active
    assert sorted(sugar.barcodes.values_list("code", flat=True)) == [
        "6001234567890",
        "6001234567891",
    ]
    assert rice.unit.code == "kg" and rice.tax_category == "zero_rated"
    moves = {
        m.product.sku: m
        for m in StockMovement.objects.select_related("product").filter(type="opening")
    }
    assert set(moves) == {"SUG-1KG", "RICE-KG"}
    assert (moves["RICE-KG"].qty_before, moves["RICE-KG"].qty_after) == (
        Decimal(0),
        Decimal("25.25"),
    )
    assert StockBalance.objects.get(product=sugar).qty == 50
    assert not StockBalance.objects.filter(product__sku="WATER-1").exists()
    audits = AuditLog.objects.filter(action="product.create")
    assert audits.count() == 4
    assert audits.get(object_id=str(sugar.pk)).after["row"] == 2
    assert AuditLog.objects.filter(action="category.create").count() == 2
    found = owner_client.get("/api/products/search", {"q": "6001234567891"}).json()
    assert [p["sku"] for p in found] == ["SUG-1KG"]


@pytest.mark.django_db
@pytest.mark.usefixtures("existing")
def test_confirm_skips_and_lists_rows_with_errors(owner_client: APIClient):
    body = post(owner_client, CONFIRM, fixture("import_errors.csv")).json()
    assert body["created_count"] == 1 and body["skipped_count"] == 16
    assert {e["row"] for e in body["errors"]} == set(range(3, 19))
    assert sorted(Product.objects.values_list("sku", flat=True)) == ["OK-1", "old-sku"]
    assert StockBalance.objects.get(product__sku="OK-1").qty == 10


@pytest.mark.django_db
def test_confirm_checks_again_and_skips_rows_taken_since_preview(owner_client: APIClient):
    data = f"{HEADER}\nA-1,First,,,piece,100,,standard,,\nA-2,Second,9001,,piece,100,,standard,,\n"
    assert post(owner_client, PREVIEW, data).json()["valid_count"] == 2
    owner_client.post(
        "/api/products",
        {
            "sku": "a-1",
            "name": "Made meanwhile",
            "unit": Unit.objects.get(code="piece").pk,
            "last_cost": "1",
            "retail_price": "1",
            "tax_category": "standard",
        },
        format="json",
    )
    body = post(owner_client, CONFIRM, data).json()
    assert [p["sku"] for p in body["products"]] == ["A-2"]
    assert body["errors"] == [
        {"row": 2, "column": "sku", "message": "SKU already belongs to Made meanwhile."}
    ]


@pytest.mark.django_db
def test_confirm_with_no_valid_rows_creates_nothing(owner_client: APIClient):
    body = post(owner_client, CONFIRM, f"{HEADER}\nX,Bad,,,dozen,1,,standard,,\n").json()
    assert body["created_count"] == 0 and body["skipped_count"] == 1
    assert not Product.objects.exists()


@pytest.mark.django_db
def test_a_race_on_insert_rolls_back_the_whole_import(
    owner_client: APIClient, monkeypatch: pytest.MonkeyPatch
):
    real = csv_import.check_file

    def check_then_race(*args: Any, **kwargs: Any) -> csv_import.CheckedFile:
        checked = real(*args, **kwargs)
        Product.objects.create(  # another till's insert, landing after the check
            sku="B-2",
            name="Racer",
            unit=Unit.objects.get(code="piece"),
            retail_price=1,
            last_cost=1,
        )
        return checked

    monkeypatch.setattr(csv_import, "check_file", check_then_race)
    data = f"{HEADER}\nB-1,One,,New cat,piece,100,,standard,,3\nB-2,Two,,,piece,100,,standard,,\n"
    resp = post(owner_client, CONFIRM, data)
    assert resp.status_code == 409
    assert not Product.objects.exists() and not Category.objects.exists()
    assert not StockMovement.objects.exists()


@pytest.mark.django_db
def test_cashier_cannot_import(make_user: UserFactory):
    c = login_client(make_user("cashier"))
    assert post(c, PREVIEW, fixture("import_valid.csv")).status_code == 403
    assert post(c, CONFIRM, fixture("import_valid.csv")).status_code == 403
    assert not Product.objects.exists()


# -- size -------------------------------------------------------------------------------


@pytest.mark.django_db
def test_5000_row_file_previews_under_10_seconds(owner_client: APIClient):
    Product.objects.bulk_create(  # existing products for the clash lookups to search
        Product(
            sku=f"OLD{i:05d}",
            name=f"Old {i}",
            unit=Unit.objects.get(code="piece"),
            retail_price=1,
            last_cost=1,
        )
        for i in range(5000)
    )
    lines = [HEADER] + [
        f"NEW{i:05d},Product {i},600{i:010d}|700{i:010d},Cat {i % 20},piece,{1000 + i},"
        f"{800 + i},standard,5,{i % 50 + 1}"
        for i in range(5000)
    ]
    data = "\n".join(lines).encode()
    start = time.perf_counter()
    resp = post(owner_client, PREVIEW, data)
    elapsed = time.perf_counter() - start
    assert resp.status_code == 200
    assert resp.json()["valid_count"] == 5000
    assert elapsed < 10, f"preview took {elapsed:.2f}s"

    resp = post(owner_client, CONFIRM, data)
    assert resp.status_code == 201 and resp.json()["created_count"] == 5000
    assert StockMovement.objects.filter(type="opening").count() == 5000


@pytest.mark.django_db
def test_huge_numbers_are_flagged_not_crashed_on(owner_client: APIClient):
    big = "1" + "0" * 40
    data = f"{HEADER}\nH-1,Huge,,,piece,{big},{big},standard,{big},{big}\n"
    body = post(owner_client, PREVIEW, data).json()
    assert errors_by_row(body)[2] == {
        (col, "Too large.") for col in ("retail_price", "cost", "min_stock", "opening_qty")
    }
