"""What the till's product grid needs: category tabs, browsing by category, low-stock
flags and product photos."""

import io
from decimal import Decimal
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from rest_framework.test import APIClient

from apps.accounts.tests.conftest import UserFactory, login_client
from apps.catalog import services
from apps.catalog.models import Barcode, Category, Product, Unit
from apps.catalog.services import IMAGE_MAX_BYTES
from apps.inventory.services import record_opening_stock
from apps.store import audit
from apps.store.models import AuditLog

SEARCH = "/api/products/search"


@pytest.fixture
def cashier_client(make_user: UserFactory) -> APIClient:
    return login_client(make_user("cashier"))


@pytest.fixture
def media_root(settings, tmp_path: Path) -> Path:
    settings.MEDIA_ROOT = tmp_path
    return tmp_path


def make_product(sku: str, name: str, category: Category | None = None, **kw: object) -> Product:
    return Product.objects.create(
        sku=sku,
        name=name,
        category=category,
        unit=Unit.objects.get(code="piece"),
        retail_price=Decimal("1000"),
        last_cost=Decimal("800"),
        **kw,
    )


def image_file(fmt: str = "JPEG", name: str = "photo.jpg", size: tuple[int, int] = (8, 8)):
    buf = io.BytesIO()
    Image.new("RGB", size, "red").save(buf, format=fmt)
    return SimpleUploadedFile(name, buf.getvalue())


def put_image(c: APIClient, pid: int, upload: SimpleUploadedFile):
    return c.put(f"/api/products/{pid}/image", {"image": upload}, format="multipart")


# Categories


@pytest.mark.django_db
def test_cashier_lists_categories_but_cannot_change_them(cashier_client: APIClient):
    drinks = Category.objects.create(name="Drinks")
    Category.objects.create(name="Bakery")
    resp = cashier_client.get("/api/categories")
    assert resp.status_code == 200
    assert [c["name"] for c in resp.json()] == ["Bakery", "Drinks"]
    assert cashier_client.post("/api/categories", {"name": "X"}, format="json").status_code == 403
    assert (
        cashier_client.patch(
            f"/api/categories/{drinks.pk}", {"name": "X"}, format="json"
        ).status_code
        == 403
    )
    assert not Category.objects.filter(name="X").exists()


# Browsing and category filter


@pytest.mark.django_db
def test_category_filter_alone_and_with_query(cashier_client: APIClient):
    drinks = Category.objects.create(name="Drinks")
    bakery = Category.objects.create(name="Bakery")
    make_product("COLA", "Cola", drinks)
    make_product("JUICE", "Juice", drinks)
    make_product("BREAD", "Bread", bakery)
    make_product("COLA-CAKE", "Cola cake", bakery)
    make_product("OLD", "Old cola", drinks, is_active=False)
    make_product("LOOSE", "Loose cola")  # no category

    def names(**params: str | int) -> list[str]:
        resp = cashier_client.get(SEARCH, params)
        assert resp.status_code == 200, resp.content
        return [r["name"] for r in resp.json()]

    assert names(category=drinks.pk) == ["Cola", "Juice"]
    assert names(category=drinks.pk, q="cola") == ["Cola"]
    assert names(category=bakery.pk, q="cola") == ["Cola cake"]
    assert names(q="cola") == ["Cola", "Cola cake", "Loose cola"]
    assert names(category=999_999) == []
    assert cashier_client.get(SEARCH, {"category": "drinks"}).status_code == 400


# Low-stock flag


@pytest.mark.django_db
def test_low_stock_flag_matches_the_low_stock_rule(cashier_client: APIClient, owner):
    below = make_product("BELOW", "Below", min_stock=Decimal("5"))
    at = make_product("AT", "At", min_stock=Decimal("5"))
    above = make_product("ABOVE", "Above", min_stock=Decimal("5"))
    make_product("NEVER", "Never stocked")  # 0 on hand, minimum 0
    record_opening_stock(owner, below, Decimal("4"))
    record_opening_stock(owner, at, Decimal("5"))
    record_opening_stock(owner, above, Decimal("6"))
    Barcode.objects.create(product=at, code="111")
    Barcode.objects.create(product=above, code="222")

    flags = {r["sku"]: r["low_stock"] for r in cashier_client.get(SEARCH).json()}
    assert flags == {"BELOW": True, "AT": True, "ABOVE": False, "NEVER": True}

    report = login_client(owner).get("/api/inventory/low-stock").json()["results"]
    assert {r["sku"] for r in report} == {sku for sku, low in flags.items() if low}

    scan = "/api/products/by-barcode"
    assert cashier_client.get(scan, {"code": "111"}).json()["low_stock"] is True
    assert cashier_client.get(scan, {"code": "222"}).json()["low_stock"] is False


# Photos


@pytest.mark.django_db
@pytest.mark.parametrize(("fmt", "ext"), [("JPEG", "jpg"), ("PNG", "png"), ("WEBP", "webp")])
def test_owner_sets_photo_shown_to_till(owner_client, cashier_client, media_root, fmt, ext):
    p = make_product("SUG", "Sugar")
    Barcode.objects.create(product=p, code="600")
    resp = put_image(owner_client, p.pk, image_file(fmt, name="evil.html"))
    assert resp.status_code == 200, resp.content
    url = resp.json()["image"]
    assert url.startswith(f"/media/products/{p.pk}-") and url.endswith(f".{ext}")
    assert (media_root / url.removeprefix("/media/")).is_file()
    assert owner_client.get(f"/api/products/{p.pk}").json()["image"] == url
    assert cashier_client.get(SEARCH, {"q": "sugar"}).json()[0]["image"] == url
    assert cashier_client.get("/api/products/by-barcode", {"code": "600"}).json()["image"] == url
    log = AuditLog.objects.get(action="product.image", object_id=str(p.pk))
    assert log.before == {"image": None}
    assert log.after == {"image": url.removeprefix("/media/")}


@pytest.mark.django_db
def test_replacing_photo_deletes_old_file(
    owner_client, media_root, django_capture_on_commit_callbacks
):
    p = make_product("SUG", "Sugar")
    with django_capture_on_commit_callbacks(execute=True):
        first = put_image(owner_client, p.pk, image_file()).json()["image"]
    with django_capture_on_commit_callbacks(execute=True):
        second = put_image(owner_client, p.pk, image_file("PNG")).json()["image"]
    assert first != second
    assert not (media_root / first.removeprefix("/media/")).exists()
    assert (media_root / second.removeprefix("/media/")).is_file()


@pytest.mark.django_db
def test_delete_photo(owner_client, media_root, django_capture_on_commit_callbacks):
    p = make_product("SUG", "Sugar")
    url = put_image(owner_client, p.pk, image_file()).json()["image"]
    with django_capture_on_commit_callbacks(execute=True):
        resp = owner_client.delete(f"/api/products/{p.pk}/image")
    assert resp.status_code == 200
    assert resp.json()["id"] == p.pk and resp.json()["image"] is None
    assert not (media_root / url.removeprefix("/media/")).exists()
    assert owner_client.get(f"/api/products/{p.pk}").json()["image"] is None
    # Removing a photo that is not there is not an error, and is not audited.
    again = owner_client.delete(f"/api/products/{p.pk}/image")
    assert again.status_code == 200 and again.json()["image"] is None
    assert AuditLog.objects.filter(action="product.image").count() == 2


@pytest.mark.django_db
def test_photo_for_unknown_product_is_not_found(owner_client, media_root):
    assert put_image(owner_client, 999_999, image_file()).status_code == 404
    assert owner_client.delete("/api/products/999999/image").status_code == 404


def _truncated_jpeg() -> SimpleUploadedFile:
    data = image_file(size=(64, 64)).read()
    return SimpleUploadedFile("cut.jpg", data[: len(data) // 2])


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("make_upload", "message"),
    [
        (lambda: SimpleUploadedFile("a.jpg", b"not an image"), "readable JPEG, PNG or WebP"),
        (_truncated_jpeg, "readable JPEG, PNG or WebP"),
        (lambda: image_file("GIF", "a.gif"), "readable JPEG, PNG or WebP"),
        (lambda: SimpleUploadedFile("big.jpg", b"\0" * (IMAGE_MAX_BYTES + 1)), "over 2 MB"),
    ],
    ids=["text", "truncated", "gif", "too-large"],
)
def test_bad_photo_is_rejected(owner_client, media_root, make_upload, message):
    p = make_product("SUG", "Sugar")
    resp = put_image(owner_client, p.pk, make_upload())
    assert resp.status_code == 400
    assert message in resp.json()["image"][0]
    p.refresh_from_db()
    assert not p.image
    assert not any(media_root.rglob("*.*"))


@pytest.mark.django_db
def test_photo_with_too_many_pixels_is_rejected(owner_client, media_root, monkeypatch):
    monkeypatch.setattr(services, "IMAGE_MAX_PIXELS", 63)
    p = make_product("SUG", "Sugar")
    resp = put_image(owner_client, p.pk, image_file())  # 8 x 8 = 64 pixels
    assert resp.status_code == 400
    assert "megapixels" in resp.json()["image"][0]


@pytest.mark.django_db
def test_camera_jpeg_with_extra_pictures_is_accepted(owner_client, media_root):
    buf = io.BytesIO()
    first, second = Image.new("RGB", (8, 8), "red"), Image.new("RGB", (8, 8), "blue")
    first.save(buf, format="MPO", save_all=True, append_images=[second])
    p = make_product("SUG", "Sugar")
    resp = put_image(owner_client, p.pk, SimpleUploadedFile("cam.jpg", buf.getvalue()))
    assert resp.status_code == 200, resp.content
    assert resp.json()["image"].endswith(".jpg")


@pytest.mark.django_db
def test_new_file_is_removed_when_the_change_fails(media_root, owner, monkeypatch):
    p = make_product("SUG", "Sugar")

    def fail(**kwargs):
        raise RuntimeError("audit down")

    monkeypatch.setattr(audit, "record", fail)
    with pytest.raises(RuntimeError):
        services.set_product_image(owner, p, image_file())
    p.refresh_from_db()
    assert not p.image
    assert not any(media_root.rglob("*.*"))


@pytest.mark.django_db
def test_photo_upload_needs_a_file(owner_client, media_root):
    p = make_product("SUG", "Sugar")
    resp = owner_client.put(f"/api/products/{p.pk}/image", {}, format="multipart")
    assert resp.status_code == 400
    assert "image" in resp.json()


@pytest.mark.django_db
def test_cashier_cannot_change_photos(cashier_client, media_root):
    p = make_product("SUG", "Sugar")
    assert put_image(cashier_client, p.pk, image_file()).status_code == 403
    assert cashier_client.delete(f"/api/products/{p.pk}/image").status_code == 403
