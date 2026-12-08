from typing import Any

from rest_framework import serializers

from apps.tax.models import TaxCategory

from .services import MAX_LINES, Quote

MONEY: dict[str, Any] = {"max_digits": 14, "decimal_places": 2}
QTY: dict[str, Any] = {"max_digits": 12, "decimal_places": 3}
RATE: dict[str, Any] = {"max_digits": 6, "decimal_places": 4}


class CartLineInSerializer(serializers.Serializer[dict[str, Any]]):
    product = serializers.IntegerField(min_value=1)
    qty = serializers.DecimalField(**QTY)


class QuoteRequestSerializer(serializers.Serializer[dict[str, Any]]):
    lines = CartLineInSerializer(many=True, max_length=MAX_LINES)  # type: ignore[call-arg]


class QuoteLineSerializer(serializers.Serializer[dict[str, Any]]):
    product = serializers.IntegerField(source="product.id")
    sku = serializers.CharField(source="product.sku")
    name = serializers.CharField(source="product.name")
    unit_code = serializers.CharField(source="product.unit.code")
    allows_fraction = serializers.BooleanField(source="product.unit.allows_fraction")
    qty = serializers.DecimalField(**QTY)
    unit_price = serializers.DecimalField(**MONEY)
    tax_category = serializers.ChoiceField(choices=TaxCategory.choices)
    tax_rate = serializers.DecimalField(**RATE)
    line_total = serializers.DecimalField(**MONEY)


class VatGroupSerializer(serializers.Serializer[dict[str, Any]]):
    tax_category = serializers.ChoiceField(choices=TaxCategory.choices)
    rate = serializers.DecimalField(**RATE)
    gross = serializers.DecimalField(**MONEY, help_text="VAT-inclusive total of the category.")
    vat = serializers.DecimalField(**MONEY)


class QuoteSerializer(serializers.Serializer[Quote]):
    lines = QuoteLineSerializer(many=True)
    subtotal = serializers.DecimalField(**MONEY, source="totals.subtotal")
    discount_total = serializers.DecimalField(**MONEY, source="totals.discount_total")
    vat = VatGroupSerializer(many=True, source="totals.vat")
    vat_total = serializers.DecimalField(**MONEY, source="totals.vat_total")
    total = serializers.DecimalField(**MONEY, source="totals.total", help_text="Total due.")
