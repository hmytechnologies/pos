from typing import Any

from rest_framework import serializers

from apps.core.dates import today_eat
from apps.sales.models import Sale
from apps.store.models import PaymentMethod

MONEY: dict[str, Any] = {"max_digits": 14, "decimal_places": 2}
QTY: dict[str, Any] = {"max_digits": 12, "decimal_places": 3}
MAX_DAYS = 366


class ReportQuerySerializer(serializers.Serializer[dict[str, Any]]):
    """Sales report filters. Both dates default to today (EAT)."""

    date_from = serializers.DateField(required=False, help_text="First EAT day, inclusive.")
    date_to = serializers.DateField(required=False, help_text="Last EAT day, inclusive.")
    cashier = serializers.IntegerField(
        min_value=1, required=False, help_text="Only this cashier's sales (user id)."
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        today = today_eat()
        first = attrs.setdefault("date_from", attrs.get("date_to", today))
        last = attrs.setdefault("date_to", max(first, today))
        if last < first:
            raise serializers.ValidationError({"date_to": ["Must not be before date_from."]})
        if (last - first).days >= MAX_DAYS:
            raise serializers.ValidationError(
                {"date_to": [f"A report covers at most {MAX_DAYS} days."]}
            )
        return attrs


class SalesTotalsSerializer(serializers.Serializer[Any]):
    sale_count = serializers.IntegerField(help_text="Sales made, voided later or not.")
    void_count = serializers.IntegerField()
    transaction_count = serializers.IntegerField(help_text="Sales that stand (not voided).")
    gross = serializers.DecimalField(
        **MONEY, help_text="VAT-inclusive line totals before discounts and voids."
    )
    discounts = serializers.DecimalField(**MONEY)
    voids = serializers.DecimalField(**MONEY, help_text="What the voided sales came to.")
    net = serializers.DecimalField(**MONEY, help_text="gross − discounts − voids.")
    vat = serializers.DecimalField(**MONEY, help_text="VAT included in net sales.")


class DayTotalsSerializer(SalesTotalsSerializer):
    date = serializers.DateField()


class DailySummarySerializer(serializers.Serializer[Any]):
    days = DayTotalsSerializer(many=True, help_text="Every day of the range, oldest first.")
    totals = SalesTotalsSerializer()


class SalesDetailRowSerializer(serializers.ModelSerializer[Sale]):
    cashier_username = serializers.CharField(source="cashier.username", read_only=True)
    gross = serializers.DecimalField(source="subtotal", **MONEY, read_only=True)
    discount = serializers.DecimalField(source="discount_total", **MONEY, read_only=True)
    vat = serializers.DecimalField(source="vat_total", **MONEY, read_only=True)
    net = serializers.DecimalField(
        **MONEY, read_only=True, help_text="The total, or 0 once voided."
    )

    class Meta:
        model = Sale
        fields = [
            "id",
            "number",
            "created_at",
            "cashier",
            "cashier_username",
            "status",
            "gross",
            "discount",
            "total",
            "vat",
            "net",
        ]
        read_only_fields = fields


class SalesDetailPageSerializer(serializers.Serializer[Any]):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    results = SalesDetailRowSerializer(many=True)
    totals = SalesTotalsSerializer(help_text="Of every sale the filters match, not only this page.")


class PaymentMethodTotalSerializer(serializers.Serializer[Any]):
    method = serializers.ChoiceField(choices=PaymentMethod.Type.choices)
    name = serializers.CharField()
    sale_count = serializers.IntegerField(help_text="Sales this method paid towards.")
    received = serializers.DecimalField(**MONEY, help_text="Applied to sales (cash after change).")
    reversed = serializers.DecimalField(**MONEY, help_text="Paid back by voids.")
    net = serializers.DecimalField(**MONEY)


class TopProductSerializer(serializers.Serializer[Any]):
    product = serializers.IntegerField()
    sku = serializers.CharField()
    name = serializers.CharField()
    unit_code = serializers.CharField()
    qty = serializers.DecimalField(**QTY)
    value = serializers.DecimalField(**MONEY, help_text="VAT-inclusive, after discounts.")


class DashboardSerializer(serializers.Serializer[Any]):
    date = serializers.DateField(help_text="Today (EAT).")
    totals = SalesTotalsSerializer()
    payment_mix = PaymentMethodTotalSerializer(many=True)
    top_by_qty = TopProductSerializer(many=True, help_text="At most 10, sales that stand only.")
    top_by_value = TopProductSerializer(many=True, help_text="At most 10, sales that stand only.")
    low_stock_count = serializers.IntegerField(
        help_text="Active products at or below their minimum stock."
    )


class ChecklistItemSerializer(serializers.Serializer[Any]):
    key = serializers.ChoiceField(
        choices=[
            "store_profile",
            "tax_rates",
            "payment_methods",
            "products",
            "users",
            "registers",
        ]
    )
    title = serializers.CharField()
    done = serializers.BooleanField()
    missing = serializers.ListField(
        child=serializers.CharField(), help_text="What is still to do; empty when done."
    )


class SetupChecklistSerializer(serializers.Serializer[Any]):
    ready = serializers.BooleanField(help_text="Every step is done.")
    items = ChecklistItemSerializer(many=True)
