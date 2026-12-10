from typing import Any

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.accounts.models import ApprovalAction, User
from apps.accounts.serializers import DiscountSpecSerializer, PriceOverrideSpecSerializer
from apps.catalog.models import PriceTier
from apps.payments.models import Payment
from apps.store.models import PaymentMethod
from apps.tax.models import TaxCategory

from .models import MONEY, QTY, RATE, BuyerIdType, HeldCart, Sale, SaleLine, SaleStatus, Void
from .receipt import ReceiptDocument
from .services import MAX_LINES, Quote, Resumed, held_tier


def price_tier_field(help_text: str) -> serializers.ChoiceField:
    return serializers.ChoiceField(
        choices=PriceTier.choices, required=False, default=PriceTier.RETAIL, help_text=help_text
    )


APPROVAL_HELP = (
    "Token from POST /api/approvals, when this needs a manager's approval. The "
    "approval must name the same values."
)


class DiscountInSerializer(DiscountSpecSerializer):
    reason = serializers.CharField(
        max_length=200,
        required=False,
        allow_blank=True,
        default="",
        help_text="Needed only above the seller's discount limit; then it must match "
        "the approval's reason.",
    )
    approval = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default="", help_text=APPROVAL_HELP
    )


class PriceOverrideInSerializer(PriceOverrideSpecSerializer):
    approval = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default="", help_text=APPROVAL_HELP
    )


class CartLineInSerializer(serializers.Serializer[dict[str, Any]]):
    product = serializers.IntegerField(min_value=1)
    qty = serializers.DecimalField(**QTY)
    price_override = PriceOverrideInSerializer(
        required=False,
        allow_null=True,
        help_text="Charge this unit price instead of the list price. Needs the "
        "price_override permission or an approval.",
    )
    discount = DiscountInSerializer(
        required=False,
        allow_null=True,
        help_text="This line's own discount. Above the seller's limit it needs the "
        "discount_above_limit permission or an approval.",
    )


TIER_HELP = (
    "The sale's price tier. Lines are priced at the product's wholesale price, or its "
    "retail price when it has none. Switching tiers re-checks every discount."
)


class QuoteRequestSerializer(serializers.Serializer[dict[str, Any]]):
    lines = CartLineInSerializer(many=True, max_length=MAX_LINES)  # type: ignore[call-arg]
    price_tier = price_tier_field(TIER_HELP)
    sale_discount = DiscountInSerializer(
        required=False,
        allow_null=True,
        help_text="A discount on the whole sale, after line discounts, spread over the "
        "lines pro rata.",
    )


class QuoteLineSerializer(serializers.Serializer[dict[str, Any]]):
    product = serializers.IntegerField(source="product.id")
    sku = serializers.CharField(source="product.sku")
    name = serializers.CharField(source="product.name")
    unit_code = serializers.CharField(source="product.unit.code")
    allows_fraction = serializers.BooleanField(source="product.unit.allows_fraction")
    qty = serializers.DecimalField(**QTY)
    price_tier = serializers.ChoiceField(
        choices=PriceTier.choices,
        help_text="The tier whose price is the list price: retail when `falls_back`.",
    )
    falls_back = serializers.BooleanField(
        help_text="A wholesale sale, but the product has no wholesale price, so it is "
        "charged at retail. Tell the cashier."
    )
    list_price = serializers.DecimalField(**MONEY, help_text="The product's price in `price_tier`.")
    unit_price = serializers.DecimalField(
        **MONEY, help_text="The price charged: the list price unless overridden."
    )
    tax_category = serializers.ChoiceField(choices=TaxCategory.choices)
    tax_rate = serializers.DecimalField(**RATE)
    line_total = serializers.DecimalField(**MONEY, help_text="qty × unit price, before discounts.")
    line_discount = serializers.DecimalField(**MONEY, help_text="This line's own discount.")
    sale_discount_share = serializers.DecimalField(
        **MONEY, help_text="This line's share of the sale discount."
    )
    net_total = serializers.DecimalField(**MONEY, help_text="After both discounts.")


class VatGroupSerializer(serializers.Serializer[dict[str, Any]]):
    tax_category = serializers.ChoiceField(choices=TaxCategory.choices)
    rate = serializers.DecimalField(**RATE)
    gross = serializers.DecimalField(**MONEY, help_text="VAT-inclusive total of the category.")
    vat = serializers.DecimalField(**MONEY)


class QuoteSerializer(serializers.Serializer[Quote]):
    price_tier = serializers.ChoiceField(choices=PriceTier.choices, help_text="As requested.")
    lines = QuoteLineSerializer(many=True)
    subtotal = serializers.DecimalField(
        **MONEY, source="totals.subtotal", help_text="Before discounts."
    )
    sale_discount = serializers.DecimalField(**MONEY, help_text="The sale-level discount.")
    discount_total = serializers.DecimalField(
        **MONEY, source="totals.discount_total", help_text="Line discounts + sale discount."
    )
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
    price_tier = price_tier_field("As in the cart quote. Stored on the sale.")
    payments = PaymentInSerializer(many=True, max_length=10)  # type: ignore[call-arg]
    sale_discount = DiscountInSerializer(
        required=False, allow_null=True, help_text="As in the cart quote."
    )
    expected_total = serializers.DecimalField(
        **MONEY,
        min_value=0,
        help_text="`total` from the last cart quote. If prices changed since, checkout "
        "returns 409 and saves nothing.",
    )
    buyer_name = serializers.CharField(
        max_length=200,
        required=False,
        allow_blank=True,
        default="",
        help_text="Optional, for business customers.",
    )
    buyer_id_type = serializers.ChoiceField(
        choices=BuyerIdType.choices,
        required=False,
        allow_blank=True,
        default="",
        help_text="Optional; what `buyer_id_number` is. Give both or neither.",
    )
    buyer_id_number = serializers.CharField(
        max_length=50,
        required=False,
        allow_blank=True,
        default="",
        help_text="Optional: the buyer's TIN, VRN or other ID number.",
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if bool(attrs["buyer_id_type"]) != bool(attrs["buyer_id_number"]):
            field = "buyer_id_type" if attrs["buyer_id_number"] else "buyer_id_number"
            raise serializers.ValidationError({field: ["Give the ID type and number together."]})
        return attrs


APPROVAL_PROBLEM_CODES = ("approval_required", "approval_invalid")


class NeededApprovalSerializer(serializers.Serializer[dict[str, Any]]):
    action = serializers.ChoiceField(choices=ApprovalAction.choices)
    line = serializers.IntegerField(
        allow_null=True, help_text="Index of the cart line; null for the sale discount."
    )
    product = serializers.IntegerField(allow_null=True, help_text="Send to POST /api/approvals.")
    qty = serializers.DecimalField(**QTY, allow_null=True, help_text="Send to POST /api/approvals.")
    sale_total = serializers.DecimalField(
        **MONEY,
        allow_null=True,
        help_text="The total before the sale discount. Send to POST /api/approvals.",
    )
    price_tier = serializers.ChoiceField(
        choices=PriceTier.choices,
        allow_null=True,
        help_text="The sale's tier for a line; null for the sale discount. Send to "
        "POST /api/approvals.",
    )


class ApprovalProblemSerializer(serializers.Serializer[dict[str, Any]]):
    """403 from the quote or checkout when a manager's approval is missing or refused."""

    detail = serializers.CharField(
        help_text='e.g. "Manager approval needed: discount above limit".'
    )
    code = serializers.ChoiceField(
        choices=APPROVAL_PROBLEM_CODES,
        help_text="approval_required: ask a manager. approval_invalid: the token was refused.",
    )
    approvals = NeededApprovalSerializer(many=True, help_text="What needs approving.")


class SaleLineSerializer(serializers.ModelSerializer[SaleLine]):
    net_total = serializers.DecimalField(**MONEY, read_only=True)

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
            "price_tier",
            "unit_price",
            "line_total",
            "line_discount",
            "sale_discount_share",
            "net_total",
            "tax_category",
            "tax_rate",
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
            "is_reversal",
        ]
        read_only_fields = fields


class VoidSerializer(serializers.ModelSerializer[Void]):
    user_username = serializers.CharField(source="user.username", read_only=True)
    manager_username = serializers.CharField(source="manager.username", read_only=True)

    class Meta:
        model = Void
        fields = [
            "reason",
            "user",
            "user_username",
            "manager",
            "manager_username",
            "register_session",
            "created_at",
        ]
        read_only_fields = fields
        extra_kwargs = {
            "user": {"help_text": "Who voided the sale."},
            "manager": {
                "help_text": "Who authorised it: the approving manager, or the user "
                "themselves when they hold void_sale."
            },
            "register_session": {
                "help_text": "The voider's session; the cash paid back counts against it."
            },
        }


class SaleSerializer(serializers.ModelSerializer[Sale]):
    cashier_username = serializers.CharField(source="cashier.username", read_only=True)
    lines = SaleLineSerializer(many=True, read_only=True)
    vat = VatGroupSerializer(many=True, source="vat_breakdown", read_only=True)
    payments = PaymentSerializer(
        many=True,
        read_only=True,
        help_text="What was paid; after a void, also one reversal (is_reversal) per payment.",
    )
    change_due = serializers.DecimalField(**MONEY, read_only=True)
    void = VoidSerializer(read_only=True, allow_null=True, help_text="Null unless voided.")
    buyer_id_type = serializers.ChoiceField(
        choices=BuyerIdType.choices,
        allow_blank=True,
        read_only=True,
        help_text="Empty when not given.",
    )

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
            "buyer_name",
            "buyer_id_type",
            "buyer_id_number",
            "price_tier",
            "lines",
            "subtotal",
            "discount_total",
            "vat",
            "vat_total",
            "total",
            "payments",
            "change_due",
            "fiscal_status",
            "void",
        ]
        read_only_fields = fields


class SaleSummarySerializer(serializers.ModelSerializer[Sale]):
    """A row of the sales history."""

    cashier_username = serializers.CharField(source="cashier.username", read_only=True)

    class Meta:
        model = Sale
        fields = [
            "id",
            "number",
            "status",
            "created_at",
            "cashier",
            "cashier_username",
            "register_session",
            "buyer_name",
            "price_tier",
            "total",
            "fiscal_status",
        ]
        read_only_fields = fields


class SaleCashierSerializer(serializers.ModelSerializer[User]):
    """Someone who made a sale, for the sales history's cashier filter."""

    class Meta:
        model = User
        fields = ["id", "username"]
        read_only_fields = fields


class SaleQuerySerializer(serializers.Serializer[dict[str, Any]]):
    """Sales history filters. All are optional and combine with AND."""

    date_from = serializers.DateField(required=False, help_text="First EAT day, inclusive.")
    date_to = serializers.DateField(required=False, help_text="Last EAT day, inclusive.")
    cashier = serializers.IntegerField(
        min_value=1,
        required=False,
        help_text="User id. Users who see only their own sales get nothing for anyone else.",
    )
    number = serializers.CharField(
        max_length=30, required=False, help_text="All or part of the sale number."
    )
    status = serializers.ChoiceField(choices=SaleStatus.choices, required=False)
    min_total = serializers.DecimalField(**MONEY, min_value=0, required=False)
    max_total = serializers.DecimalField(**MONEY, min_value=0, required=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        first, last = attrs.get("date_from"), attrs.get("date_to")
        if first and last and last < first:
            raise serializers.ValidationError({"date_to": ["Must not be before date_from."]})
        low, high = attrs.get("min_total"), attrs.get("max_total")
        if low is not None and high is not None and high < low:
            raise serializers.ValidationError({"max_total": ["Must not be below min_total."]})
        return attrs


class VoidRequestSerializer(serializers.Serializer[dict[str, Any]]):
    reason = serializers.CharField(max_length=200)
    approval = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
        default="",
        help_text="Without the void_sale permission: token from POST /api/approvals for "
        "this sale and the same reason.",
    )


class SaleReceiptLineSerializer(serializers.Serializer[dict[str, Any]]):
    name = serializers.CharField()
    qty = serializers.DecimalField(**QTY)
    unit_code = serializers.CharField()
    unit_price = serializers.DecimalField(**MONEY)
    line_discount = serializers.DecimalField(**MONEY)
    line_total = serializers.DecimalField(**MONEY, help_text="Before the line discount.")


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
    price_tier = serializers.ChoiceField(
        choices=PriceTier.choices,
        help_text="The tier the sale was priced at; print it on wholesale sales.",
    )
    buyer_name = serializers.CharField(help_text="Empty when not given.")
    buyer_id_type = serializers.ChoiceField(
        choices=BuyerIdType.choices, allow_blank=True, help_text="Empty when not given."
    )
    buyer_id_number = serializers.CharField()
    lines = SaleReceiptLineSerializer(many=True)
    subtotal = serializers.DecimalField(**MONEY)
    sale_discount = serializers.DecimalField(**MONEY, help_text="Discount on the whole sale.")
    discount_total = serializers.DecimalField(**MONEY)
    vat = VatGroupSerializer(many=True)
    vat_total = serializers.DecimalField(**MONEY)
    total = serializers.DecimalField(**MONEY)
    payments = SaleReceiptPaymentSerializer(many=True)
    change_due = serializers.DecimalField(**MONEY)


class HoldLineInSerializer(serializers.Serializer[dict[str, Any]]):
    product = serializers.IntegerField(min_value=1)
    qty = serializers.DecimalField(**QTY)


class HoldRequestSerializer(serializers.Serializer[dict[str, Any]]):
    lines = HoldLineInSerializer(many=True, max_length=MAX_LINES)  # type: ignore[call-arg]
    price_tier = price_tier_field("The cart's price tier; resuming re-quotes at it.")


class HeldLineSerializer(serializers.Serializer[dict[str, Any]]):
    product = serializers.IntegerField()
    sku = serializers.CharField(help_text="As when the cart was held.")
    name = serializers.CharField(help_text="As when the cart was held.")
    qty = serializers.DecimalField(**QTY)


class HeldCartSerializer(serializers.ModelSerializer[HeldCart]):
    """A held cart waiting to be resumed."""

    user_username = serializers.CharField(source="user.username", read_only=True)
    price_tier = serializers.SerializerMethodField()
    lines = HeldLineSerializer(many=True, source="cart.lines", read_only=True)

    class Meta:
        model = HeldCart
        fields = [
            "id",
            "created_at",
            "user",
            "user_username",
            "price_tier",
            "item_count",
            "total",
            "lines",
        ]
        read_only_fields = fields
        extra_kwargs = {
            "item_count": {"help_text": "Number of lines in the cart."},
            "total": {"help_text": "The quoted total when the cart was held; resuming re-quotes."},
        }

    @extend_schema_field(serializers.ChoiceField(choices=PriceTier.choices))
    def get_price_tier(self, obj: HeldCart) -> str:
        return held_tier(obj)


class DroppedLineSerializer(serializers.Serializer[dict[str, Any]]):
    product = serializers.IntegerField()
    sku = serializers.CharField()
    name = serializers.CharField()
    qty = serializers.DecimalField(**QTY)
    reason = serializers.CharField(help_text="Why the line was left out, to show the cashier.")


class ResumedCartSerializer(serializers.Serializer[Resumed]):
    id = serializers.IntegerField(source="held.id", help_text="The held cart resumed.")
    quote = QuoteSerializer(
        help_text="The cart re-quoted at current prices and rates: put these lines back "
        "in the till."
    )
    dropped = DroppedLineSerializer(many=True, help_text="Lines that could not be restored.")
