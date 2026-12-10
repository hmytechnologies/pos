from typing import Any

from rest_framework import serializers

from apps.tax.models import TaxCategory

from .models import Category, PriceHistory, Product, Unit

IMAGE_HELP = "Site-relative URL of the product photo, e.g. /media/products/12-ab.jpg; null if none."


def image_url(product: Product) -> str | None:
    return product.image.url if product.image else None


class CategorySerializer(serializers.ModelSerializer[Category]):
    class Meta:
        model = Category
        fields = ["id", "name"]
        read_only_fields = ["id"]
        extra_kwargs: dict[str, dict[str, Any]] = {
            "name": {"validators": []}
        }  # duplicates are checked in services


class UnitSerializer(serializers.ModelSerializer[Unit]):
    class Meta:
        model = Unit
        fields = ["id", "code", "allows_fraction"]


class ProductSerializer(serializers.ModelSerializer[Product]):
    """Management view. Includes cost, so it is only served to `manage_products`."""

    barcodes = serializers.SerializerMethodField()
    unit_code = serializers.CharField(source="unit.code", read_only=True)
    allows_fraction = serializers.BooleanField(source="unit.allows_fraction", read_only=True)
    purchase_unit_code = serializers.CharField(
        source="purchase_unit.code", read_only=True, default=None
    )
    category_name = serializers.CharField(source="category.name", read_only=True, default=None)
    image = serializers.SerializerMethodField(help_text=IMAGE_HELP)

    class Meta:
        model = Product
        fields = [
            "id",
            "sku",
            "name",
            "category",
            "category_name",
            "unit",
            "unit_code",
            "allows_fraction",
            "purchase_unit",
            "purchase_unit_code",
            "conversion_factor",
            "retail_price",
            "wholesale_price",
            "last_cost",
            "min_stock",
            "tax_category",
            "is_active",
            "barcodes",
            "image",
        ]
        read_only_fields = fields

    def get_barcodes(self, obj: Product) -> list[str]:
        return [b.code for b in obj.barcodes.all()]

    def get_image(self, obj: Product) -> str | None:
        return image_url(obj)


class ProductWriteSerializer(serializers.ModelSerializer[Product]):
    barcodes = serializers.ListField(
        child=serializers.CharField(max_length=64), required=False, allow_empty=True
    )
    confirm_zero_price = serializers.BooleanField(required=False, default=False)

    class Meta:
        model = Product
        fields = [
            "sku",
            "name",
            "category",
            "unit",
            "purchase_unit",
            "conversion_factor",
            "retail_price",
            "wholesale_price",
            "last_cost",
            "min_stock",
            "tax_category",
            "is_active",
            "barcodes",
            "confirm_zero_price",
        ]
        validators: list[object] = []  # uniqueness is checked in services (names the clash)
        extra_kwargs: dict[str, dict[str, Any]] = {
            "sku": {"validators": [], "max_length": 64},
            "retail_price": {"min_value": 0},
            "wholesale_price": {
                "min_value": 0,
                "help_text": "Null: no wholesale price; wholesale sales charge retail.",
            },
            "last_cost": {"min_value": 0},
            "min_stock": {"min_value": 0},
            "purchase_unit": {"help_text": "Unit goods may be received in, e.g. carton."},
            "conversion_factor": {
                "help_text": "Sale units in one purchase unit, e.g. 24. Set with purchase_unit."
            },
        }

    def validate_sku(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("This field may not be blank.")
        return value

    def validate_name(self, value: str) -> str:
        return value.strip()


class ProductListQuerySerializer(serializers.Serializer[dict[str, str]]):
    q = serializers.CharField(required=False, allow_blank=True)
    status = serializers.ChoiceField(
        choices=["active", "inactive", "all"], required=False, default="active"
    )
    category = serializers.IntegerField(required=False)


class ProductSearchQuerySerializer(serializers.Serializer[dict[str, Any]]):
    q = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        help_text="Name, SKU or barcode. Empty: every active product by name, for browsing.",
    )
    category = serializers.IntegerField(required=False, help_text="Only this category.")
    limit = serializers.IntegerField(required=False, min_value=1, max_value=100, default=20)


class ProductSearchResultSerializer(serializers.ModelSerializer[Product]):
    """What the till gets. Never carries cost."""

    barcodes = serializers.SerializerMethodField()
    unit_code = serializers.CharField(source="unit.code", read_only=True)
    allows_fraction = serializers.BooleanField(source="unit.allows_fraction", read_only=True)
    stock_qty = serializers.DecimalField(
        max_digits=12, decimal_places=3, read_only=True, help_text="Stock on hand."
    )
    low_stock = serializers.BooleanField(
        read_only=True, help_text="Stock on hand is at or below the product's minimum stock."
    )
    image = serializers.SerializerMethodField(help_text=IMAGE_HELP)

    class Meta:
        model = Product
        fields = [
            "id",
            "sku",
            "name",
            "unit_code",
            "allows_fraction",
            "retail_price",
            "wholesale_price",
            "tax_category",
            "barcodes",
            "stock_qty",
            "low_stock",
            "image",
        ]
        read_only_fields = fields

    def get_barcodes(self, obj: Product) -> list[str]:
        return [b.code for b in obj.barcodes.all()]

    def get_image(self, obj: Product) -> str | None:
        return image_url(obj)


class BarcodeQuerySerializer(serializers.Serializer[dict[str, str]]):
    code = serializers.CharField(max_length=64)


class PriceHistorySerializer(serializers.ModelSerializer[PriceHistory]):
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = PriceHistory
        fields = ["id", "field", "old_value", "new_value", "username", "created_at"]
        read_only_fields = fields


class ProductImageUploadSerializer(serializers.Serializer[dict[str, Any]]):
    image = serializers.FileField(help_text="A JPEG, PNG or WebP image, at most 2 MB.")


class ImportUploadSerializer(serializers.Serializer[dict[str, Any]]):
    file = serializers.FileField(
        help_text="An Excel .xlsx file, or a CSV file (UTF-8, comma-separated)."
    )
    confirm_zero_price = serializers.BooleanField(
        required=False, default=False, help_text="Import rows whose retail_price is 0."
    )


class ImportColumnSerializer(serializers.Serializer[Any]):
    name = serializers.CharField()
    # Declared fields are popped off the class by DRF, so these names are safe.
    label = serializers.CharField(help_text="The template's header for this column.")  # type: ignore[assignment]
    required = serializers.BooleanField()  # type: ignore[assignment]
    description = serializers.CharField()
    example = serializers.CharField()


class ImportErrorSerializer(serializers.Serializer[Any]):
    row = serializers.IntegerField(help_text="Spreadsheet row number; the header is row 1.")
    column = serializers.CharField(
        help_text="Column name (see the columns' labels); blank when it is about the whole row.",
    )
    message = serializers.CharField()


class ImportRowSerializer(serializers.Serializer[Any]):
    row = serializers.IntegerField()
    sku = serializers.CharField()
    name = serializers.CharField()
    barcodes = serializers.ListField(child=serializers.CharField())
    category = serializers.CharField(allow_null=True)
    unit = serializers.CharField()
    retail_price = serializers.DecimalField(max_digits=14, decimal_places=2)
    cost = serializers.DecimalField(max_digits=14, decimal_places=2)
    tax_category = serializers.ChoiceField(choices=TaxCategory.choices)
    min_stock = serializers.DecimalField(max_digits=12, decimal_places=3)
    opening_qty = serializers.DecimalField(max_digits=12, decimal_places=3, allow_null=True)


class ImportPreviewSerializer(serializers.Serializer[Any]):
    total_rows = serializers.IntegerField(help_text="Non-blank data rows in the file.")
    valid_count = serializers.IntegerField()
    skipped_count = serializers.IntegerField(help_text="Rows with at least one error.")
    new_categories = serializers.ListField(
        child=serializers.CharField(), help_text="Categories the import would create."
    )
    rows = ImportRowSerializer(many=True, help_text="The valid rows, as they would be saved.")
    errors = ImportErrorSerializer(many=True)  # type: ignore[assignment]  # see above


class ImportedProductSerializer(serializers.Serializer[Any]):
    row = serializers.IntegerField()
    id = serializers.IntegerField()
    sku = serializers.CharField()


class ImportResultSerializer(serializers.Serializer[Any]):
    total_rows = serializers.IntegerField()
    created_count = serializers.IntegerField()
    skipped_count = serializers.IntegerField()
    opening_movements = serializers.IntegerField()
    new_categories = serializers.ListField(child=serializers.CharField())
    products = ImportedProductSerializer(many=True)
    errors = ImportErrorSerializer(  # type: ignore[assignment]  # see ImportColumnSerializer
        many=True, help_text="Why each skipped row was skipped."
    )
