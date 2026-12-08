from typing import Any

from rest_framework import serializers

from .models import Category, PriceHistory, Product, Unit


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
    category_name = serializers.CharField(source="category.name", read_only=True, default=None)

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
            "retail_price",
            "last_cost",
            "min_stock",
            "tax_category",
            "is_active",
            "barcodes",
        ]
        read_only_fields = fields

    def get_barcodes(self, obj: Product) -> list[str]:
        return [b.code for b in obj.barcodes.all()]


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
            "retail_price",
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
            "last_cost": {"min_value": 0},
            "min_stock": {"min_value": 0},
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


class ProductSearchQuerySerializer(serializers.Serializer[dict[str, str]]):
    q = serializers.CharField(min_length=1)
    limit = serializers.IntegerField(required=False, min_value=1, max_value=100, default=20)


class ProductSearchResultSerializer(serializers.ModelSerializer[Product]):
    """What the till gets. Never carries cost."""

    barcodes = serializers.SerializerMethodField()
    unit_code = serializers.CharField(source="unit.code", read_only=True)
    allows_fraction = serializers.BooleanField(source="unit.allows_fraction", read_only=True)
    stock_qty = serializers.DecimalField(
        max_digits=12, decimal_places=3, read_only=True, help_text="Stock on hand."
    )

    class Meta:
        model = Product
        fields = [
            "id",
            "sku",
            "name",
            "unit_code",
            "allows_fraction",
            "retail_price",
            "tax_category",
            "barcodes",
            "stock_qty",
        ]
        read_only_fields = fields

    def get_barcodes(self, obj: Product) -> list[str]:
        return [b.code for b in obj.barcodes.all()]


class BarcodeQuerySerializer(serializers.Serializer[dict[str, str]]):
    code = serializers.CharField(max_length=64)


class PriceHistorySerializer(serializers.ModelSerializer[PriceHistory]):
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = PriceHistory
        fields = ["id", "field", "old_value", "new_value", "username", "created_at"]
        read_only_fields = fields
