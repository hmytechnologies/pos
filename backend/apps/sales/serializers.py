from typing import Any

from rest_framework import serializers

from apps.payments.models import Payment
from apps.store.models import PaymentMethod
from apps.tax.models import TaxCategory

from .models import MONEY, QTY, RATE, Sale, SaleLine, SaleStatus
from .receipt import ReceiptDocument
from .services import MAX_LINES, Quote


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


class PaymentInSerializer(serializers.Serializer[dict[str, Any]]):
    method = serializers.ChoiceField(choices=PaymentMethod.Type.choices)
    tendered = serializers.DecimalField(
        **MONEY,
        min_value=0,
        help_text="Cash: what the customer handed over; cash covers whatever the other "
        "payments leave, and the rest is change. Non-cash: the amount that method covers.",
    )
    reference = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
        default="",
        help_text="Required for mobile money, card and bank transfer; not allowed for cash.",
    )


class CheckoutRequestSerializer(serializers.Serializer[dict[str, Any]]):
    idempotency_key = serializers.UUIDField(
        help_text="Made by the till once per sale. Resend it unchanged when retrying Pay."
    )
    lines = CartLineInSerializer(many=True, max_length=MAX_LINES)  # type: ignore[call-arg]
    payments = PaymentInSerializer(many=True, max_length=10)  # type: ignore[call-arg]
    expected_total = serializers.DecimalField(
        **MONEY,
        min_value=0,
        help_text="`total` from the last cart quote. If prices changed since, checkout "
        "returns 409 and saves nothing.",
    )


class SaleLineSerializer(serializers.ModelSerializer[SaleLine]):
    class Meta:
        model = SaleLine
        fields = [
            "line_no",
            "product",
            "sku",
            "name",
            "unit_code",
            "allows_fraction",
            "qty",
            "unit_price",
            "line_discount",
            "tax_category",
            "tax_rate",
            "line_total",
        ]  # never unit_cost: cashiers do not see cost (D14)
        read_only_fields = fields


class PaymentSerializer(serializers.ModelSerializer[Payment]):
    method = serializers.ChoiceField(source="method.type", choices=PaymentMethod.Type.choices)

    class Meta:
        model = Payment
        fields = [
            "method",
            "amount",
            "tendered",
            "change_given",
            "reference",
            "manually_recorded",
        ]
        read_only_fields = fields


class SaleSerializer(serializers.ModelSerializer[Sale]):
    cashier_username = serializers.CharField(source="cashier.username", read_only=True)
    lines = SaleLineSerializer(many=True, read_only=True)
    vat = VatGroupSerializer(many=True, source="vat_breakdown", read_only=True)
    payments = PaymentSerializer(many=True, read_only=True)
    change_due = serializers.DecimalField(**MONEY, read_only=True)

    class Meta:
        model = Sale
        fields = [
            "id",
            "number",
            "status",
            "created_at",
            "register_session",
            "cashier",
            "cashier_username",
            "lines",
            "subtotal",
            "discount_total",
            "vat",
            "vat_total",
            "total",
            "payments",
            "change_due",
            "fiscal_status",
        ]
        read_only_fields = fields


class SaleReceiptLineSerializer(serializers.Serializer[dict[str, Any]]):
    name = serializers.CharField()
    qty = serializers.DecimalField(**QTY)
    unit_code = serializers.CharField()
    unit_price = serializers.DecimalField(**MONEY)
    line_discount = serializers.DecimalField(**MONEY)
    line_total = serializers.DecimalField(**MONEY)


class SaleReceiptPaymentSerializer(serializers.Serializer[dict[str, Any]]):
    method = serializers.ChoiceField(choices=PaymentMethod.Type.choices)
    amount = serializers.DecimalField(**MONEY)
    tendered = serializers.DecimalField(**MONEY)
    change_given = serializers.DecimalField(**MONEY)
    reference = serializers.CharField()
    manually_recorded = serializers.BooleanField(
        help_text='Print "manually recorded" next to this line (BR-009).'
    )


class SaleReceiptSerializer(serializers.Serializer[ReceiptDocument]):
    """Internal receipt for 80mm paper. Has no fiscal fields (BR-010)."""

    notice = serializers.CharField(help_text="Print at the top and the bottom.")
    copy_label = serializers.CharField(help_text='"COPY" on a reprint, otherwise empty.')
    store_name = serializers.CharField()
    address = serializers.CharField()
    phone = serializers.CharField()
    tin = serializers.CharField()
    vrn = serializers.CharField()
    header = serializers.CharField()
    footer = serializers.CharField()
    sale_number = serializers.CharField()
    status = serializers.ChoiceField(choices=SaleStatus.choices)
    issued_at = serializers.CharField(help_text="DD/MM/YYYY HH:mm, EAT.")
    cashier = serializers.CharField()
    lines = SaleReceiptLineSerializer(many=True)
    subtotal = serializers.DecimalField(**MONEY)
    discount_total = serializers.DecimalField(**MONEY)
    vat = VatGroupSerializer(many=True)
    vat_total = serializers.DecimalField(**MONEY)
    total = serializers.DecimalField(**MONEY)
    payments = SaleReceiptPaymentSerializer(many=True)
    change_due = serializers.DecimalField(**MONEY)
