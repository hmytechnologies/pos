from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from rest_framework import serializers

from apps.catalog.models import Product

from .models import AdjustmentReason, GoodsReceipt, MovementType, StockAdjustment, StockMovement

QTY = {"max_digits": 12, "decimal_places": 3, "min_value": Decimal("0.001")}


class OpeningStockSerializer(serializers.Serializer[dict[str, Any]]):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.select_related("unit"))
    qty = serializers.DecimalField(**QTY)  # type: ignore[arg-type]


class ReceiptLineInSerializer(serializers.Serializer[dict[str, Any]]):
    product = serializers.PrimaryKeyRelatedField(
        queryset=Product.objects.select_related("unit", "purchase_unit")
    )
    qty = serializers.DecimalField(**QTY)  # type: ignore[arg-type]
    unit_cost = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=0,
        help_text="Cost of one unit as received: per purchase unit when in_purchase_unit.",
    )
    in_purchase_unit = serializers.BooleanField(
        required=False,
        default=False,
        help_text="qty and unit_cost are in the product's purchase unit (e.g. cartons).",
    )


class ReceiptCreateSerializer(serializers.Serializer[dict[str, Any]]):
    supplier_name = serializers.CharField(max_length=200)
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    lines = ReceiptLineInSerializer(many=True, allow_empty=False)


class ReceiptLineSerializer(serializers.Serializer[dict[str, Any]]):
    product = serializers.IntegerField(source="product_id")
    sku = serializers.CharField(source="product.sku")
    name = serializers.CharField(source="product.name")
    qty = serializers.DecimalField(
        max_digits=12, decimal_places=3, help_text="As received, in unit_code."
    )
    unit_cost = serializers.DecimalField(
        max_digits=14, decimal_places=2, help_text="As received, per unit_code."
    )
    in_purchase_unit = serializers.BooleanField()
    unit_code = serializers.CharField(help_text="The unit qty was received in.")
    factor = serializers.DecimalField(
        max_digits=12, decimal_places=3, help_text="Sale units per unit_code, as at the draft."
    )
    sale_qty = serializers.DecimalField(
        max_digits=12, decimal_places=3, help_text="qty × factor: what the stock rises by."
    )
    sale_unit_cost = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        help_text="unit_cost ÷ factor, half-up to 2 dp: the product's new last_cost.",
    )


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
            "purchase_qty",
            "purchase_unit",
            "username",
            "created_at",
        ]
        read_only_fields = fields
        extra_kwargs: dict[str, dict[str, Any]] = {
            "purchase_qty": {"help_text": "Qty in the purchase unit, for goods received in one."}
        }


class MovementQuerySerializer(serializers.Serializer[dict[str, Any]]):
    product = serializers.IntegerField(required=False)
    type = serializers.ChoiceField(choices=MovementType.choices, required=False)
    user = serializers.IntegerField(
        min_value=1, required=False, help_text="Only movements this user made (user id)."
    )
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


class AdjustmentCreateSerializer(serializers.Serializer[dict[str, Any]]):
    """Give a count (`counted_qty` with `expected_qty`) or a `delta`. Without
    `stock_adjust`, send the `approval` token a manager gave for this same product,
    qty, reason and note."""

    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.select_related("unit"))
    counted_qty = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        min_value=Decimal(0),
        required=False,
        allow_null=True,
        help_text="The qty counted on the shelf. Send `expected_qty` with it.",
    )
    expected_qty = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        required=False,
        allow_null=True,
        help_text="With `counted_qty`: the qty the stock showed when counting. The stock "
        "changes by counted − expected, so sales since the count are kept.",
    )
    delta = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        required=False,
        allow_null=True,
        help_text="The change: negative for damage, expiry or theft.",
    )
    reason = serializers.ChoiceField(choices=AdjustmentReason.choices)
    note = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    approval = serializers.CharField(
        required=False, allow_blank=True, default="", help_text="Token from POST /api/approvals."
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if (attrs.get("counted_qty") is None) == (attrs.get("delta") is None):
            raise serializers.ValidationError(
                {"counted_qty": ["Give either the counted qty or the change (delta)."]}
            )
        if (attrs.get("counted_qty") is None) != (attrs.get("expected_qty") is None):
            raise serializers.ValidationError(
                {"expected_qty": ["Send expected_qty with counted_qty, and not with delta."]}
            )
        return attrs


class AdjustmentSerializer(serializers.ModelSerializer[StockAdjustment]):
    sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    qty_delta = serializers.DecimalField(max_digits=12, decimal_places=3, read_only=True)
    username = serializers.CharField(source="user.username", read_only=True)
    approver_username = serializers.CharField(source="approver.username", read_only=True)

    class Meta:
        model = StockAdjustment
        fields = [
            "id",
            "product",
            "sku",
            "product_name",
            "reason",
            "note",
            "counted_qty",
            "expected_qty",
            "qty_before",
            "qty_after",
            "qty_delta",
            "username",
            "approver_username",
            "created_at",
        ]
        read_only_fields = fields


class AdjustmentQuerySerializer(serializers.Serializer[dict[str, Any]]):
    product = serializers.IntegerField(required=False)
    reason = serializers.ChoiceField(choices=AdjustmentReason.choices, required=False)
