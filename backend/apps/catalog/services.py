"""Product, category and barcode changes, each committed with its audit and price history."""

import uuid
from decimal import Decimal
from typing import Any

from django.apps import apps
from django.core.files.uploadedfile import UploadedFile
from django.db import IntegrityError, transaction
from django.db.models import (
    BooleanField,
    Case,
    DecimalField,
    ExpressionWrapper,
    F,
    Func,
    IntegerField,
    OuterRef,
    Q,
    QuerySet,
    Subquery,
    Value,
    When,
)
from django.db.models.functions import Coalesce
from PIL import Image
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from apps.store import audit
from apps.store.services import default_branch

from .models import Barcode, Category, PriceField, PriceHistory, Product, Unit

SEARCH_LIMIT_MAX = 100
IMAGE_MAX_BYTES = 2 * 1024 * 1024
# Pillow format -> file extension. The extension comes from the content, never the upload.
# MPO is how Pillow reports the JPEGs many phone cameras write.
IMAGE_FORMATS = {"JPEG": "jpg", "MPO": "jpg", "PNG": "png", "WEBP": "webp"}
# Far above what the SPA uploads (it resizes to 800 px), low enough to decode safely.
IMAGE_MAX_PIXELS = 25_000_000
_PRICE_FIELDS = (PriceField.RETAIL_PRICE, PriceField.WHOLESALE_PRICE, PriceField.LAST_COST)


def normalize_barcodes(codes: list[str]) -> list[str]:
    seen: dict[str, None] = {}
    for raw in codes:
        code = raw.strip()
        if not code:
            raise ValidationError({"barcodes": ["A barcode cannot be empty."]})
        if code in seen:
            raise ValidationError({"barcodes": [f"Barcode {code} is listed twice."]})
        seen[code] = None
    return list(seen)


def _check_unique(sku: str | None, codes: list[str] | None, product: Product | None) -> None:
    """Name the clashing product, so the user can see what to fix (M3 edge cases)."""
    own = product.pk if product else 0  # no row has pk 0
    if sku is not None:
        clash = Product.objects.filter(sku__iexact=sku).exclude(pk=own).first()
        if clash:
            raise ValidationError({"sku": [f"SKU {sku} already belongs to {clash.name}."]})
    if codes:
        clash_code = (
            Barcode.objects.filter(code__in=codes)
            .exclude(product_id=own)
            .select_related("product")
            .first()
        )
        if clash_code:
            raise ValidationError(
                {
                    "barcodes": [
                        f"Barcode {clash_code.code} already belongs to {clash_code.product.name}."
                    ]
                }
            )


def _check_zero_price(data: dict[str, Any], confirm: bool) -> None:
    if confirm:
        return
    field: str
    for field in ("retail_price", "wholesale_price"):
        if field in data and data[field] == 0:
            raise ValidationError(
                {field: ["A zero price needs confirmation: send confirm_zero_price."]}
            )


def snapshot(product: Product) -> dict[str, Any]:
    return {
        "sku": product.sku,
        "name": product.name,
        "category": product.category_id,
        "unit": product.unit_id,
        "purchase_unit": product.purchase_unit_id,
        "conversion_factor": None
        if product.conversion_factor is None
        else str(product.conversion_factor),
        "retail_price": str(product.retail_price),
        "wholesale_price": None
        if product.wholesale_price is None
        else str(product.wholesale_price),
        "last_cost": str(product.last_cost),
        "min_stock": str(product.min_stock),
        "tax_category": product.tax_category,
        "is_active": product.is_active,
        "barcodes": sorted(b.code for b in product.barcodes.all()),
    }


def _translate_integrity(exc: IntegrityError) -> ValidationError:
    # Only reachable when two requests race past the checks above.
    return ValidationError({"detail": ["SKU or barcode was taken by another request. Retry."]})


@transaction.atomic
def create_product(
    actor: User, data: dict[str, Any], barcodes: list[str], *, confirm_zero_price: bool = False
) -> Product:
    codes = normalize_barcodes(barcodes)
    _check_zero_price(data, confirm_zero_price)
    _check_conversion(data["unit"], data.get("purchase_unit"), data.get("conversion_factor"))
    _check_unique(data["sku"], codes, None)
    try:
        with transaction.atomic():
            product = Product.objects.create(**data)
            Barcode.objects.bulk_create([Barcode(product=product, code=c) for c in codes])
    except IntegrityError as exc:
        raise _translate_integrity(exc) from exc
    audit.record(
        actor=actor,
        action="product.create",
        object_type="Product",
        object_id=product.pk,
        after=snapshot(product),
    )
    return product


@transaction.atomic
def update_product(
    actor: User,
    product: Product,
    data: dict[str, Any],
    barcodes: list[str] | None,
    *,
    confirm_zero_price: bool = False,
) -> Product:
    # NO KEY UPDATE does not conflict with the KEY SHARE locks Postgres takes when a row
    # referencing the product (movement, sale line) is inserted, so a till that has
    # already written sale lines cannot deadlock with this edit.
    locked = Product.objects.select_for_update(no_key=True).get(pk=product.pk)
    codes = normalize_barcodes(barcodes) if barcodes is not None else None
    _check_zero_price(data, confirm_zero_price)
    _check_unique(data.get("sku"), codes, locked)
    if "unit" in data and data["unit"] != locked.unit:
        _check_unit_change(locked, data["unit"])
    if data.keys() & {"unit", "purchase_unit", "conversion_factor"}:
        merged = {
            f: data[f] if f in data else getattr(locked, f)
            for f in ("unit", "purchase_unit", "conversion_factor")
        }
        _check_conversion(**merged)
    before = snapshot(locked)
    old_prices = {f: getattr(locked, f) for f in _PRICE_FIELDS}
    for name, value in data.items():
        setattr(locked, name, value)
    try:
        with transaction.atomic():
            locked.save()
            if codes is not None:
                locked.barcodes.exclude(code__in=codes).delete()
                have = set(locked.barcodes.values_list("code", flat=True))
                Barcode.objects.bulk_create(
                    [Barcode(product=locked, code=c) for c in codes if c not in have]
                )
    except IntegrityError as exc:
        raise _translate_integrity(exc) from exc
    locked = Product.objects.get(pk=locked.pk)
    for field in _PRICE_FIELDS:
        new: Decimal | None = getattr(locked, field)
        if new != old_prices[field]:
            PriceHistory.objects.create(
                product=locked, field=field, old_value=old_prices[field], new_value=new, user=actor
            )
    after = snapshot(locked)
    if before != after:
        audit.record(
            actor=actor,
            action="product.update",
            object_type="Product",
            object_id=locked.pk,
            before=before,
            after=after,
        )
    return locked


def _check_conversion(
    unit: Unit, purchase_unit: Unit | None, conversion_factor: Decimal | None
) -> None:
    """A purchase unit needs a factor and the other way round. The factor is positive,
    and whole when the sale unit is: 1 carton cannot be 24.5 pieces (FR-015)."""
    if purchase_unit is None and conversion_factor is None:
        return
    if purchase_unit is None:
        raise ValidationError({"purchase_unit": ["A conversion factor needs a purchase unit."]})
    if conversion_factor is None:
        raise ValidationError({"conversion_factor": ["A purchase unit needs a conversion factor."]})
    if conversion_factor <= 0:
        raise ValidationError({"conversion_factor": ["The conversion factor must be above 0."]})
    if not unit.allows_fraction and conversion_factor != conversion_factor.to_integral_value():
        raise ValidationError(
            {
                "conversion_factor": [
                    f"{unit.code} only allows whole quantities, so the factor must be whole."
                ]
            }
        )


def _check_unit_change(product: Product, unit: Unit) -> None:
    """A whole-number unit cannot take over stock or draft receipt lines with fractions:
    the fraction could never be sold or received again."""
    if unit.allows_fraction:
        return
    balance = apps.get_model("inventory", "StockBalance")
    line = apps.get_model("inventory", "GoodsReceiptLine")
    whole = Func(F("qty"), function="TRUNC", output_field=DecimalField())
    stranded = (
        balance.objects.filter(product=product).exclude(qty=whole).exists()
        or line.objects.filter(product=product, receipt__status="draft")
        .exclude(sale_qty=Func(F("sale_qty"), function="TRUNC", output_field=DecimalField()))
        .exists()
    )
    if stranded:
        raise ValidationError(
            {
                "unit": [
                    f"{product.name} has fractional stock or draft receipt lines; "
                    f"{unit.code} only allows whole quantities."
                ]
            }
        )


@transaction.atomic
def save_category(actor: User, name: str, category: Category | None = None) -> Category:
    name = name.strip()
    clash = Category.objects.filter(name__iexact=name)
    if category:
        clash = clash.exclude(pk=category.pk)
    if clash.exists():
        raise ValidationError({"name": [f"Category {name} already exists."]})
    before = {"name": category.name} if category else None
    try:
        with transaction.atomic():
            if category is None:
                category = Category.objects.create(name=name)
                action = "category.create"
            else:
                if category.name == name:
                    return category
                category.name = name
                category.save(update_fields=["name"])
                action = "category.update"
    except IntegrityError as exc:  # raced past the exists() check above
        raise ValidationError({"name": [f"Category {name} already exists."]}) from exc
    audit.record(
        actor=actor,
        action=action,
        object_type="Category",
        object_id=category.pk,
        before=before,
        after={"name": name},
    )
    return category


def search_filter(query: str) -> Q:
    """Rows whose name or SKU contains the text, or a barcode starts with it."""
    q = query.strip()
    return (
        Q(name__icontains=q)
        | Q(sku__icontains=q)
        | Q(pk__in=Barcode.objects.filter(code__startswith=q).values("product_id"))
    )


def _with_stock(qs: QuerySet[Product]) -> QuerySet[Product]:
    """Annotate `stock_qty`, stock on hand at the branch (0 when never stocked), and
    `low_stock`, the low-stock report's rule: at or below the minimum (FR-026)."""
    balance = apps.get_model("inventory", "StockBalance")  # inventory imports catalog
    on_hand = balance.objects.filter(product=OuterRef("pk"), branch=default_branch())
    return qs.annotate(
        stock_qty=Coalesce(
            Subquery(on_hand.values("qty")[:1]),
            Value(Decimal(0)),
            output_field=DecimalField(max_digits=12, decimal_places=3),
        )
    ).annotate(
        low_stock=ExpressionWrapper(Q(stock_qty__lte=F("min_stock")), output_field=BooleanField())
    )


def search_products(query: str, limit: int, category: int | None = None) -> QuerySet[Product]:
    """Active products with stock on hand, optionally in one category. With a query, those
    matching name, SKU or barcode: exact barcode, then exact SKU, then prefix matches,
    then the rest by name. Without one, all of them by name, for browsing."""
    q = query.strip()
    qs = _with_stock(Product.objects.filter(is_active=True))
    if category is not None:
        qs = qs.filter(category_id=category)
    order: tuple[str, ...] = ("name", "id")
    if q:
        rank = Case(
            When(pk__in=Barcode.objects.filter(code=q).values("product_id"), then=Value(0)),
            When(sku__iexact=q, then=Value(1)),
            When(Q(sku__istartswith=q) | Q(name__istartswith=q), then=Value(2)),
            default=Value(3),
            output_field=IntegerField(),
        )
        qs = qs.filter(search_filter(q)).annotate(rank=rank)
        order = ("rank", *order)
    return (
        qs.select_related("unit", "category")
        .prefetch_related("barcodes")
        .order_by(*order)[: min(limit, SEARCH_LIMIT_MAX)]
    )


def find_by_barcode(code: str) -> Product | None:
    """The active product carrying exactly this barcode, with stock on hand."""
    return (
        _with_stock(Product.objects.filter(is_active=True, barcodes__code=code.strip()))
        .select_related("unit")
        .prefetch_related("barcodes")
        .first()
    )


def _image_extension(upload: "UploadedFile[bytes]") -> str:
    """Check the upload is a whole JPEG, PNG or WebP image of at most 2 MB and
    IMAGE_MAX_PIXELS, and return the extension its content calls for."""
    if upload.size is None or upload.size > IMAGE_MAX_BYTES:
        raise ValidationError(
            {"image": [f"The photo is over {IMAGE_MAX_BYTES // 1024 // 1024} MB."]}
        )
    # Only these parsers ever see the bytes. The JPEG one also opens MPO files.
    formats = ["JPEG", "PNG", "WEBP"]
    try:
        with Image.open(upload, formats=formats) as img:
            fmt = img.format
            # Checked before load(): a small PNG can decode to hundreds of MB.
            too_big = img.width * img.height > IMAGE_MAX_PIXELS
            img.verify()  # structure and checksums
        if not too_big:
            upload.seek(0)
            with Image.open(upload, formats=formats) as img:
                img.load()  # decodes every pixel: catches truncated files
    except Exception as exc:  # Pillow raises many types for a foreign or broken file
        raise ValidationError(
            {"image": ["The photo must be a readable JPEG, PNG or WebP image."]}
        ) from exc
    finally:
        upload.seek(0)
    if too_big:
        raise ValidationError(
            {"image": [f"The photo is over {IMAGE_MAX_PIXELS // 1_000_000} megapixels."]}
        )
    assert fmt is not None
    return IMAGE_FORMATS[fmt]


def _delete_file_after_commit(product: Product, name: str) -> None:
    if name:
        storage = product.image.storage
        # robust: a file left behind must not turn the committed change into an error.
        transaction.on_commit(lambda: storage.delete(name), robust=True)


def set_product_image(actor: User, product: Product, upload: "UploadedFile[bytes]") -> Product:
    """Give the product a new photo. The old file is deleted once the change commits;
    the new one is deleted if it does not."""
    ext = _image_extension(upload)
    storage = product.image.storage
    new = ""
    try:
        with transaction.atomic():
            locked = Product.objects.select_for_update(no_key=True).get(
                pk=product.pk
            )  # see update_product
            old = locked.image.name or ""
            locked.image.save(f"{locked.pk}-{uuid.uuid4().hex}.{ext}", upload, save=False)
            new = locked.image.name or ""
            locked.save(update_fields=["image"])
            _delete_file_after_commit(locked, old)
            audit.record(
                actor=actor,
                action="product.image",
                object_type="Product",
                object_id=locked.pk,
                before={"image": old or None},
                after={"image": new},
            )
    except BaseException:
        if new:
            storage.delete(new)
        raise
    return locked


@transaction.atomic
def remove_product_image(actor: User, product: Product) -> Product:
    """Remove the product's photo, if it has one, and delete the file once that commits."""
    locked = Product.objects.select_for_update(no_key=True).get(pk=product.pk)  # see update_product
    old = locked.image.name or ""
    if not old:
        return locked
    locked.image = ""
    locked.save(update_fields=["image"])
    _delete_file_after_commit(locked, old)
    audit.record(
        actor=actor,
        action="product.image",
        object_type="Product",
        object_id=locked.pk,
        before={"image": old},
        after={"image": None},
    )
    return locked


def set_last_cost(actor: User, product_id: int, new_cost: Decimal) -> Product:
    """Change a product's cost and record it in the price history. The only path other
    apps (goods receiving) may use to change `last_cost`. Call inside a transaction."""
    locked = Product.objects.select_for_update(no_key=True).get(pk=product_id)  # see update_product
    old = locked.last_cost
    if new_cost != old:
        locked.last_cost = new_cost
        locked.save(update_fields=["last_cost"])
        PriceHistory.objects.create(
            product=locked,
            field=PriceField.LAST_COST,
            old_value=old,
            new_value=new_cost,
            user=actor,
        )
    return locked
