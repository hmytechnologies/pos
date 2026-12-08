from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from rest_framework import serializers

from apps.catalog.models import Product

from .models import GoodsReceipt, MovementType, StockMovement

QTY = {"max_digits": 12, "decimal_places": 3, "min_value": Decimal("0.001")}


class OpeningStockSerializer(serializers.Serializer[dict[str, Any]]):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.select_related("unit"))
    qty = serializers.DecimalField(**QTY)  # type: ignore[arg-type]


class ReceiptLineInSerializer(serializers.Serializer[dict[str, Any]]):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.select_related("unit"))
    qty = serializers.DecimalField(**QTY)  # type: ignore[arg-type]
    unit_cost = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=0)


class ReceiptCreateSerializer(serializers.Serializer[dict[str, Any]]):
    supplier_name = serializers.CharField(max_length=200)
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    lines = ReceiptLineInSerializer(many=True, allow_empty=False)


class ReceiptLineSerializer(serializers.Serializer[dict[str, Any]]):
    product = serializers.IntegerField(source="product_id")
    sku = serializers.CharField(source="product.sku")
    name = serializers.CharField(source="product.name")
    qty = serializers.DecimalField(max_digits=12, decimal_places=3)
    unit_cost = serializers.DecimalField(max_digits=14, decimal_places=2)


class ReceiptSerializer(serializers.ModelSerializer[GoodsReceipt]):
    username = serializers.CharField(source="user.username", read_only=True)
    lines = ReceiptLineSerializer(many=True, read_only=True)

    class Meta:
        model = GoodsReceipt
        fields = [
            "id",
            "supplier_name",
            "reference",
            "status",
            "username",
            "created_at",
            "confirmed_at",
            "lines",
        ]
        read_only_fields = fields


class MovementSerializer(serializers.ModelSerializer[StockMovement]):
    sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = StockMovement
        fields = [
            "id",
            "product",
            "sku",
            "product_name",
            "type",
            "qty_delta",
            "qty_before",
            "qty_after",
            "reference_type",
            "reference_id",
            "username",
            "created_at",
        ]
        read_only_fields = fields


class MovementQuerySerializer(serializers.Serializer[dict[str, Any]]):
    product = serializers.IntegerField(required=False)
    type = serializers.ChoiceField(choices=MovementType.choices, required=False)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        first, last = attrs.get("date_from"), attrs.get("date_to")
        if first and last and last < first:
            raise serializers.ValidationError({"date_to": ["Must not be before date_from."]})
        return attrs


class StockQuerySerializer(serializers.Serializer[dict[str, Any]]):
    q = serializers.CharField(required=False, allow_blank=True)
    include_inactive = serializers.BooleanField(required=False, default=False)


class StockRowSerializer(serializers.Serializer[Any]):
    """Stock on hand. `last_cost` and `stock_value` appear only with `view_cost_profit`."""

    product = serializers.IntegerField(source="id")
    sku = serializers.CharField()
    name = serializers.CharField()
    unit_code = serializers.CharField(source="unit.code")
    allows_fraction = serializers.BooleanField(source="unit.allows_fraction")
    is_active = serializers.BooleanField()
    min_stock = serializers.DecimalField(max_digits=12, decimal_places=3)
    qty = serializers.DecimalField(max_digits=12, decimal_places=3)
    last_cost = serializers.DecimalField(max_digits=14, decimal_places=2, required=False)
    stock_value = serializers.DecimalField(max_digits=14, decimal_places=2, required=False)

    def to_representation(self, instance: Any) -> dict[str, Any]:
        data = super().to_representation(instance)
        if self.context.get("show_cost"):
            value = (instance.qty * instance.last_cost).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            data["stock_value"] = str(value)
        else:
            data.pop("last_cost", None)
            data.pop("stock_value", None)
        return data
